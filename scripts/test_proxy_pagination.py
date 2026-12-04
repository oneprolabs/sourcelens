"""Exercise production nginx configs against a local API using synthetic data.

Run with `python -m unittest scripts.test_proxy_pagination`. Requires Docker,
OpenSSL, nginx:latest and a SourceLens backend image (build with
`docker build --target backend -t sourcelens-api:latest .`). Set
PAGINATION_API_IMAGE to use another local backend image.
"""

import http.client
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
NGINX = ROOT / "docker/nginx"
LIST_PATH = "/api/lens/assistants/"
QUERY = "page_size=1&include_disabled=false"

FIXTURES = """
from accounts.models import AgentToken
from django.contrib.auth import get_user_model
from lens.models import Assistant, LensNode

user = get_user_model().objects.create_user(username="pagination-test")
node = LensNode.objects.create(name="Pagination Test Node", workspace_path="/workspace")
for i in range(3):
    Assistant.objects.create(
        name=f"Pagination Assistant {i}",
        slug=f"pagination-assistant-{i}",
        lensnode=node,
        selected_task="knowledge_qa",
        visibility=Assistant.Visibility.PUBLIC,
    )
_, token = AgentToken.issue(user, expires_at=None)
print(token)
"""

EDGE_CONFIG = """
server {
    listen 443 ssl;
    ssl_certificate /etc/nginx/certs/nginx-selfsigned.crt;
    ssl_certificate_key /etc/nginx/certs/nginx-selfsigned.key;
    resolver 127.0.0.11 ipv6=off;
    location / {
        set $origin http://origin:80;
        proxy_pass $origin;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
"""


def docker(*args):
    """Run a local Docker command without pulling missing images."""
    result = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=180,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return result.stdout.strip()


class ProxyPaginationTests(unittest.TestCase):
    """Follow the API's own links through each supported entry point."""

    @classmethod
    def setUpClass(cls):
        """Start the API with an ephemeral database, plus a TLS edge."""
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.config = Path(directory.name)
        cls.certs = cls.config / "certs"
        cls.certs.mkdir()
        certificate = cls.certs / "nginx-selfsigned.crt"
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", str(cls.certs / "nginx-selfsigned.key"), "-out", str(certificate),
            ],
            capture_output=True, check=True,
        )
        cls.tls = ssl.create_default_context(cafile=str(certificate))
        cls.network = f"sourcelens-pagination-{uuid4().hex[:12]}"
        docker("network", "create", cls.network)
        cls.addClassCleanup(docker, "network", "rm", cls.network)

        api = docker(
            "run", "--pull=never", "-d", "--network", cls.network,
            "--network-alias", "sourcelens-api-blue", "--network-alias", "backend-api",
            "-v", f"{ROOT / 'backend'}:/opt/backend:ro", "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "DATABASE_URL=sqlite:////tmp/pagination.sqlite3", "-e", "CACHE_BACKEND=locmem",
            "-e", "DJANGO_DEBUG=false", "-e", "TURNSTILE_ENABLED=false", "--entrypoint", "sh",
            os.getenv("PAGINATION_API_IMAGE", "sourcelens-api:latest"), "-ec",
            "python manage.py migrate --no-input && touch /tmp/pagination-ready && "
            "exec uvicorn core.asgi:application --host 0.0.0.0 --port 8000",
        )
        cls.addClassCleanup(docker, "rm", "-f", api)
        deadline = time.monotonic() + 90
        while True:
            try:
                docker("exec", api, "test", "-f", "/tmp/pagination-ready")
                break
            except RuntimeError:
                if time.monotonic() >= deadline or docker("inspect", "-f", "{{.State.Status}}", api) != "running":
                    raise RuntimeError(docker("logs", api)) from None
                time.sleep(0.5)
        cls.token = docker("exec", api, "python", "manage.py", "shell", "-c", FIXTURES).splitlines()[-1]

        edge_config = cls.config / "edge"
        edge_config.mkdir()
        (edge_config / "default.conf").write_text(EDGE_CONFIG)
        cls.edge = docker(
            "run", "-d", *cls.nginx_args(
                "-v", f"{edge_config}:/etc/nginx/conf.d:ro", "-p", "127.0.0.1::443",
            ),
        )
        cls.addClassCleanup(docker, "rm", "-f", cls.edge)
        cls.peer = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", cls.edge)

    @classmethod
    def nginx_args(cls, *options):
        """Share the network and synthetic TLS certificate across nginx containers."""
        return (
            "--pull=never", "--network", cls.network, *options,
            "-v", f"{cls.certs}:/etc/nginx/certs:ro", "nginx:latest",
        )

    def request(self, url, authenticated=True):
        """Make one request without following redirects."""
        parts = urlsplit(url)
        if parts.scheme == "https":
            conn = http.client.HTTPSConnection(parts.netloc, context=self.tls, timeout=5)
        else:
            conn = http.client.HTTPConnection(parts.netloc, timeout=5)
        headers = {"Authorization": f"Bearer {self.token}"} if authenticated else {}
        try:
            conn.request("GET", parts.path + ("?" + parts.query if parts.query else ""), headers=headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def check_pages(self, origin):
        """Check both link directions and use each unchanged to fetch its page."""

        def get_page(url, number):
            parts = urlsplit(url)
            self.assertEqual(f"{parts.scheme}://{parts.netloc}", origin)
            self.assertEqual(parts.path, LIST_PATH)
            params = parse_qs(QUERY)
            if number != 1:
                params["page"] = [str(number)]
            self.assertEqual(parse_qs(parts.query), params)
            status, body = self.request(url)
            self.assertEqual(status, 200, body[:300])
            page = json.loads(body)["data"]
            self.assertEqual(page["count"], 3)
            self.assertEqual(len(page["results"]), 1)
            return page

        first = get_page(f"{origin}{LIST_PATH}?{QUERY}", 1)
        self.assertIsNone(first["previous"])
        second = get_page(first["next"], 2)
        third = get_page(second["next"], 3)
        self.assertIsNone(third["next"])
        self.assertEqual(len({page["results"][0]["uuid"] for page in (first, second, third)}), 3)
        self.assertEqual(get_page(third["previous"], 2), second)
        self.assertEqual(get_page(second["previous"], 1), first)

    def test_assistant_links_keep_origin_through_production_ingress(self):
        """Check edge TLS, direct HTTP and direct TLS in both production modes."""
        for mode in ("blue-green", "standalone"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(dir=self.config) as directory:
                config = Path(directory)
                conf_dir = "/etc/nginx/conf.d"
                if mode == "blue-green":
                    shutil.copytree(
                        NGINX / "conf.d", config, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("upstream.conf", "trusted-peers"),
                    )
                    shutil.copyfile(NGINX / "upstream.conf.default", config / "upstream.conf")
                    mounts = ("-v", f"{config}:{conf_dir}:ro")
                else:
                    shutil.copytree(
                        NGINX / "conf.d/proxy-headers", config / "proxy-headers",
                        ignore=shutil.ignore_patterns("trusted-peers"),
                    )
                    mounts = (
                        "-v", f"{NGINX / 'default.standalone.conf'}:{conf_dir}/default.conf:ro",
                        "-v", f"{NGINX / 'conf.d/ui-errors'}:{conf_dir}/ui-errors:ro",
                        "-v", f"{config / 'proxy-headers'}:{conf_dir}/proxy-headers:ro",
                    )
                docker("run", "--rm", *self.nginx_args(*mounts), "nginx", "-t")
                trusted = config / "proxy-headers/trusted-peers"
                trusted.mkdir()
                (trusted / "edge.conf").write_text(f"{self.peer} 1;\n")
                inner = docker(
                    "run", "-d", *self.nginx_args(
                        *mounts, "--network-alias", "origin", "-p", "127.0.0.1::80", "-p", "127.0.0.1::443",
                    ),
                )
                try:
                    docker("exec", inner, "nginx", "-t")
                    http = "http://" + docker("port", inner, "80/tcp")
                    direct_tls = "https://" + docker("port", inner, "443/tcp")
                    edge_tls = "https://" + docker("port", self.edge, "443/tcp")
                    deadline = time.monotonic() + 10
                    while True:
                        try:
                            if self.request(f"{http}/health", authenticated=False)[0] == 200:
                                break
                        except OSError:
                            pass
                        if time.monotonic() >= deadline:
                            self.fail(f"Local API did not become ready: {docker('logs', inner)}")
                        time.sleep(0.2)
                    for entry in (edge_tls, http, direct_tls):
                        with self.subTest(entry=entry):
                            self.check_pages(entry)
                finally:
                    docker("rm", "-f", inner)
