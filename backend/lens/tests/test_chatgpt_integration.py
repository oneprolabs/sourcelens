"""Exercise the connector's discovery and server-side authorization boundaries."""

import base64
import hashlib
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4
from urllib.parse import parse_qs, urlencode, urlsplit

from accounts.models import Tenant, TenantMembership
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from lens.chatgpt.oauth import digest
from lens.execution import _lensnode_dispatch, execute_answer_run
from lens.runtime_capabilities import SNAPSHOT_KEY
from lens.runtime_catalog import CODEX_CONNECTION
from lens.tests.runtime_fixtures import runtime_contract, runtime_node
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.models import (
    Assistant,
    AssistantAccess,
    ChatGPTGrant,
    ChatGPTInvocation,
    LensNode,
    Message,
    Run,
    RunExecution,
    Session,
)
from lens.services import (
    LensNodeDispatchError,
    create_execution_run,
    create_run_execution_snapshot,
    dispatch_run_to_lensnode,
    validate_execution_authority,
)
from rest_framework_simplejwt.tokens import RefreshToken

ORIGIN = "https://connector.example.test"
CALLBACK = "https://chatgpt.com/connector/oauth/test"
RESOURCE = f"{ORIGIN}/api/mcp/assistants"
VERIFIER = "x" * 43


@override_settings(
    CHATGPT_ORIGIN=ORIGIN,
    CHATGPT_CLIENT_ID="example",
    CHATGPT_CLIENT_SECRET="fixture-secret",
    CHATGPT_REDIRECT_URI=CALLBACK,
)
class ChatGPTProtocolTests(TestCase):
    """Test that anonymous clients cannot use tools or obtain credentials."""

    def test_discovery_and_authentication(self):
        metadata = self.client.get("/.well-known/oauth-protected-resource/api/mcp/assistants")
        self.assertEqual(metadata.json()["resource"], RESOURCE)
        self.assertEqual(metadata.json()["authorization_servers"], [ORIGIN])
        issuer = self.client.get("/.well-known/oauth-authorization-server").json()
        for field, route in {
            "authorization_endpoint": "authorize",
            "token_endpoint": "token",
            "revocation_endpoint": "revoke",
        }.items():
            self.assertEqual(issuer[field], f"{ORIGIN}/api/oauth/{route}")
        unauthorized = self.client.post(
            "/api/mcp/assistants",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            content_type="application/json",
        )
        self.assertEqual(unauthorized.status_code, 401)
        self.assertIn(
            f'resource_metadata="{ORIGIN}/.well-known/oauth-protected-resource/api/mcp/assistants"',
            unauthorized.headers["WWW-Authenticate"],
        )
        self.assertEqual(self.client.post("/api/chatgpt/mcp").status_code, 404)

    def test_only_the_registered_redirect_and_resource_are_valid(self):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
        params = {
            "response_type": "code",
            "client_id": "example",
            "redirect_uri": CALLBACK,
            "scope": "assistants:use",
            "state": "test-state",
            "resource": RESOURCE,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        authorize = "/api/oauth/authorize"
        for invalid in (
            {"redirect_uri": "https://invalid.example/other"},
            {"resource": "https://other.example"},
            {"resource": f"{ORIGIN}/api/chatgpt/mcp"},
        ):
            result = self.client.get(authorize, {**params, **invalid})
            self.assertEqual(result.status_code, 400)
            self.assertNotIn("Location", result.headers)
        with patch("lens.chatgpt.oauth.AUTHORIZATIONS_PER_IP_PER_MINUTE", 1):
            valid = self.client.get(authorize, params, HTTP_X_REAL_IP="192.0.2.1")
            throttled = self.client.get(authorize, params, HTTP_X_REAL_IP="192.0.2.1")
            separate = self.client.get(authorize, params, HTTP_X_REAL_IP="192.0.2.2")
        self.assertEqual(throttled.status_code, 429)
        self.assertEqual(separate.status_code, 302)
        self.assertEqual(valid.status_code, 302)
        location = urlsplit(valid.headers["Location"])
        self.assertEqual(location.path, "/chatgpt/connect")
        self.assertEqual(list(parse_qs(location.query)), ["request"])

    def test_code_and_refresh_rotation_and_revocation(self):
        tenant = Tenant.objects.create(name="Example", slug="example")
        user = get_user_model().objects.create_user(username="member")
        member = TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(name="Node", labels={"chatgpt_read_only_v1": True})
        assistant = Assistant.objects.create(
            name="Example", slug="example", tenant=tenant, owner_user=user, lensnode=node
        )
        outside = Tenant.objects.create(name="Other", slug="other")
        Assistant.objects.create(
            name="Other",
            slug="other",
            tenant=outside,
            lensnode=node,
            visibility=Assistant.Visibility.PUBLIC,
        )
        self._exercise_grants(user, member, tenant, assistant)

    @override_settings(CHATGPT_ASSISTANTS=())
    def test_grant_tracks_current_assistant_access(self):
        """An account may connect before it can see an assistant and gain or lose access later."""
        tenant = Tenant.objects.create(name="Live access", slug="live-access")
        user = get_user_model().objects.create_user(username="live-member")
        TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(
            name="Live access node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            labels={"chatgpt_read_only_v1": True},
            tasks=[{"name": "knowledge_qa"}],
        )
        assistant = Assistant.objects.create(
            name="Private available", slug="private-available", tenant=tenant, lensnode=node,
            visibility=Assistant.Visibility.PRIVATE, capability=Assistant.Capability.KNOWLEDGE_QA,
        )
        foreign = Tenant.objects.create(name="Other workspace", slug="other-workspace")
        foreign_assistant = Assistant.objects.create(
            name="Foreign public", slug="foreign-public", tenant=foreign, lensnode=node,
            visibility=Assistant.Visibility.PUBLIC,
        )
        Assistant.objects.create(
            name="No read-only node", slug="no-read-only-node", tenant=tenant,
            visibility=Assistant.Visibility.TENANT,
        )
        Assistant.objects.create(
            name="Smart", slug="smart-fixture", tenant=tenant, lensnode=node,
            visibility=Assistant.Visibility.TENANT, routing_mode=Assistant.Mode.SMART,
        )
        Assistant.objects.create(
            name="Disabled", slug="disabled-fixture", tenant=tenant, lensnode=node,
            visibility=Assistant.Visibility.TENANT, is_enabled=False,
        )

        challenge = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
        pending = self.client.get(
            "/api/oauth/authorize",
            {
                "response_type": "code", "client_id": "example", "redirect_uri": CALLBACK,
                "scope": "assistants:use", "state": "live-permissions", "resource": RESOURCE,
                "code_challenge": challenge, "code_challenge_method": "S256",
            },
            HTTP_X_REAL_IP="192.0.2.42",
        )
        self.assertEqual(pending.status_code, 302)
        request_id = parse_qs(urlsplit(pending.headers["Location"]).query)["request"][0]
        approved = self.client.post(
            f"/api/oauth/consent/{request_id}",
            HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}",
        )
        self.assertEqual(approved.status_code, 200)
        code = parse_qs(urlsplit(approved.json()["return_url"]).query)["code"][0]
        tokens = self.client.post(
            "/api/oauth/token",
            urlencode({
                "client_id": "example", "client_secret": "fixture-secret", "grant_type": "authorization_code",
                "code": code, "redirect_uri": CALLBACK, "code_verifier": VERIFIER,
            }),
            content_type="application/x-www-form-urlencoded",
        )
        self.assertEqual(tokens.status_code, 200)
        access = tokens.json()["access_token"]

        def tool(name, **arguments):
            return self._call_tool(access, name, arguments)

        self.assertEqual(tool("list_assistants")["structuredContent"]["assistants"], [])
        question = {"assistant_id": str(assistant.uuid), "question": "What is the fixture answer?"}
        self.assertTrue(tool("ask_assistant", **question)["isError"])
        self.assertTrue(tool("ask_assistant", **{**question, "assistant_id": str(foreign_assistant.uuid)})["isError"])

        access_row = AssistantAccess.objects.create(assistant=assistant, user=user)
        self.assertEqual(
            tool("list_assistants")["structuredContent"]["assistants"],
            [{"id": str(assistant.uuid), "name": assistant.name}],
        )
        submitted = tool("ask_assistant", **question)["structuredContent"]
        run = Run.objects.get(uuid=submitted["run_reference"])
        Message.objects.filter(pk=run.output_message_id).update(content="Fixture")
        Run.objects.filter(pk=run.pk).update(status=Run.Status.DONE)
        lookup = {"run_reference": str(run.uuid)}
        self.assertEqual(tool("get_run_result", **lookup)["structuredContent"]["answer"], "Fixture")

        access_row.delete()
        self.assertEqual(tool("list_assistants")["structuredContent"]["assistants"], [])
        self.assertTrue(tool("ask_assistant", **question, session_reference=submitted["session_reference"])["isError"])
        self.assertTrue(tool("get_run_result", **lookup)["isError"])

    def test_list_assistants_can_continue_past_the_first_page(self):
        """A large tenant can discover every compatible assistant."""
        tenant = Tenant.objects.create(name="Large", slug="large")
        user = get_user_model().objects.create_user(username="large-member")
        member = TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(name="Large node", labels={"chatgpt_read_only_v1": True})
        assistants = Assistant.objects.bulk_create([
            Assistant(name=f"Assistant {i}", slug=f"large-{i}", tenant=tenant, owner_user=user, lensnode=node)
            for i in range(101)
        ])
        access = "p" * 43
        expires = timezone.now() + timedelta(minutes=10)
        ChatGPTGrant.objects.create(
            membership=member, membership_version=member.auth_version, client_id="example", resource=RESOURCE,
            assistants=[], access_digest=digest(access), refresh_digest=digest("page-refresh"),
            access_expires_at=expires, expires_at=expires,
        )

        first = self._call_tool(access, "list_assistants", {})["structuredContent"]
        self.assertEqual(len(first["assistants"]), 100)
        second = self._call_tool(access, "list_assistants", {"cursor": first["next_cursor"]})["structuredContent"]
        self.assertEqual(len(second["assistants"]), 1)
        self.assertNotIn("next_cursor", second)
        self.assertCountEqual(
            [row["id"] for row in first["assistants"] + second["assistants"]],
            [str(assistant.uuid) for assistant in assistants],
        )
        self.assertTrue(self._call_tool(access, "list_assistants", {"cursor": "invalid"})["isError"])

    def _call_tool(self, access, name, arguments):
        """Call the public MCP tool endpoint with an OAuth access token."""
        response = self.client.post(
            "/api/mcp/assistants",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {access}",
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["result"]

    def test_worker_rechecks_the_original_oauth_grant_after_queueing(self):
        """An OAuth rotation preserves the grant, but revocation stops its Run."""
        tenant = Tenant.objects.create(name="Grant tenant", slug="grant-tenant")
        user = get_user_model().objects.create_user(username="grant-member")
        member = TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(
            name="Grant node", owner_tenant=tenant,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
            labels={"chatgpt_read_only_v1": True}, tasks=[{"name": "general_chat"}],
        )
        assistant = Assistant.objects.create(
            name="Grant assistant", slug="grant-assistant", tenant=tenant, owner_user=user, lensnode=node,
        )
        access = "r" * 43
        expires = timezone.now() + timedelta(minutes=10)
        grant = ChatGPTGrant.objects.create(
            membership=member, membership_version=member.auth_version, client_id="example", resource=RESOURCE,
            access_digest=digest(access), refresh_digest=digest("queued-refresh"),
            access_expires_at=expires, expires_at=expires,
        )
        result = self._call_tool(access, "ask_assistant", {"assistant_id": str(assistant.uuid), "question": "Question"})
        self.assertFalse(result.get("isError"), result)
        run = Run.objects.get(uuid=result["structuredContent"]["run_reference"])
        self.assertEqual(run.chatgpt_invocation.grant_id, grant.pk)
        grant.access_digest = digest("new-access")
        grant.save(update_fields=["access_digest"])
        validate_execution_authority(run)
        grant.revoked_at = timezone.now()
        grant.save(update_fields=["revoked_at"])
        with patch("lens.execution._build_execution_graph") as graph:
            with self.assertRaisesMessage(LensNodeDispatchError, "EXECUTION_IDENTITY_UNAVAILABLE"):
                execute_answer_run(run)
            graph.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)

    def test_worker_preserves_the_read_only_execution_snapshot(self):
        """A read-only run must never reload grants for plugins or skills."""
        user = get_user_model().objects.create_user(username="dispatch-member")
        node = runtime_node(
            name="Dispatch node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            labels={"chatgpt_read_only_v1": True},
            tasks=[{"name": "general_chat"}],
        )
        assistant = Assistant.objects.create(name="Dispatch", slug="dispatch", lensnode=node)
        session = Session.objects.create(assistant=assistant, user=user, source=Session.Source.CHATGPT)
        message = Message.objects.create(session=session, sequence=1, role=Message.Role.USER, content="Question")
        run = Run.objects.create(session=session, lensnode=node, input_message=message, status=Run.Status.RUNNING)
        execution = RunExecution.objects.create(
            run=run, lensnode=node, task="general_chat", runtime_snapshot={
                "chatgpt_read_only_v1": True, SNAPSHOT_KEY: runtime_contract(run, profile="external_read_only"),
            }
        )

        with (
            patch("lens.services.build_loaded_plugins", side_effect=AssertionError("Unexpected plugin load")),
            patch("lens.services.build_loaded_skills", side_effect=AssertionError("Unexpected Skill load")),
            patch("lens.execution.dispatch_run_to_lensnode") as dispatch,
        ):
            _lensnode_dispatch({"run": run})

        dispatch.assert_called_once()
        execution.refresh_from_db()
        self.assertEqual(execution.loaded_plugins, [])
        self.assertEqual(execution.loaded_skills, [])
        self.assertEqual(execution.loaded_mcps, [])

    def test_chatgpt_keeps_its_read_only_boundaries_with_acp(self):
        """Connector read-only filtering still applies when ACP is selected."""
        tenant = Tenant.objects.create(name="Connector tenant", slug="connector-tenant")
        user = get_user_model().objects.create_user(username="acp-connector-member")
        member = TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(
            name="Read-only connector node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            labels={"chatgpt_read_only_v1": True, **runtime_labels(
                "fixture-r1", profile="external_read_only", task="code_analysis",
            )},
        )
        assistant = Assistant.objects.create(
            name="ACP connector",
            slug="acp-connector",
            tenant=tenant,
            owner_user=user,
            visibility=Assistant.Visibility.TENANT,
            lensnode=node,
            capability=Assistant.Capability.CODE_ANALYSIS,
            runtime_connection_id=CODEX_CONNECTION, agent_model_ref=uuid4(),
        )
        session = Session.objects.create(
            assistant=assistant, user=user, tenant=tenant, source=Session.Source.CHATGPT,
        )

        run = create_execution_run(session, "Question", enqueue=False)
        access = "c" * 43
        expires = timezone.now() + timedelta(minutes=10)
        grant = ChatGPTGrant.objects.create(
            membership=member, membership_version=member.auth_version, client_id="example", resource=RESOURCE,
            access_digest=digest(access), refresh_digest=digest("acp-refresh"),
            access_expires_at=expires, expires_at=expires,
        )
        ChatGPTInvocation.objects.create(grant=grant, run=run)

        execution = run.execution
        self.assertIs(execution.runtime_snapshot["chatgpt_read_only_v1"], True)
        self.assertEqual(execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertEqual(execution.loaded_plugins, [])
        self.assertEqual(execution.loaded_skills, [])
        self.assertEqual(execution.loaded_mcps, [])
        with (
            patch("lens.services.get_channel_layer", return_value=object()),
            patch("lens.services._publish_lensnode_message") as publish,
        ):
            dispatch_run_to_lensnode(run, "Question")
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertIs(payload["chatgpt_read_only_v1"], True)

    def test_chatgpt_execution_budget_respects_lower_assistant_limits(self):
        """Connector ceilings cap higher budgets without replacing lower ones."""
        user = get_user_model().objects.create_user(username="budget-member")
        node = runtime_node(name="Budget node")
        for configured, expected in (
            ((5000, 5, 3), (5000, 5, 3)),
            ((50000, 50, 30), (20000, 15, 20)),
            ((0, 0, 0), (20000, 15, 20)),
        ):
            with self.subTest(configured=configured):
                tokens, turns, calls = configured
                assistant = Assistant.objects.create(
                    name="Budget",
                    slug=f"budget-{tokens}",
                    lensnode=node,
                    settings={
                        "execution_budget": {"max_tokens": tokens, "max_agent_turns": turns},
                        "tool_budget": {"max_calls": calls},
                    },
                )
                session = Session.objects.create(assistant=assistant, user=user, source=Session.Source.CHATGPT)
                message = Message.objects.create(session=session, sequence=1, role=Message.Role.USER, content="Question")
                run = Run.objects.create(session=session, lensnode=node, input_message=message)
                execution = create_run_execution_snapshot(
                    run, chatgpt_read_only=True, agent_runtime=runtime_contract(run, profile="external_read_only"),
                )

                self.assertEqual(
                    (
                        execution.token_budget_max_tokens,
                        execution.runtime_snapshot["max_agent_turns"],
                        execution.runtime_snapshot["tool_budget"]["max_calls"],
                    ),
                    expected,
                )
                self.assertEqual(execution.token_budget_final_reserve_tokens, expected[0] // 5)
                self.assertEqual(execution.token_budget_profile, "standard")

    def _exercise_grants(self, user, member, tenant, assistant):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
        login = str(RefreshToken.for_user(user).access_token)

        def post(path, fields):
            return self.client.post(
                f"/api/oauth/{path}", urlencode(fields), content_type="application/x-www-form-urlencoded"
            )

        def connect():
            pending = self.client.get(
                "/api/oauth/authorize",
                {
                    "response_type": "code",
                    "client_id": "example",
                    "redirect_uri": CALLBACK,
                    "scope": "assistants:use",
                    "state": "test-state",
                    "resource": RESOURCE,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
            )
            request_id = parse_qs(urlsplit(pending.headers["Location"]).query)["request"][0]
            consent = f"/api/oauth/consent/{request_id}"
            self.assertEqual(self.client.post(consent).status_code, 401)
            approved = self.client.post(consent, HTTP_AUTHORIZATION=f"Bearer {login}")
            code = parse_qs(urlsplit(approved.json()["return_url"]).query)["code"][0]
            auth = {"client_id": "example", "client_secret": "fixture-secret"}
            fields = {**auth, "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK}
            self.assertEqual(post("token", {**fields, "code_verifier": "z" * 43}).status_code, 400)
            tokens = post("token", {**fields, "code_verifier": VERIFIER}).json()
            self.assertEqual(post("token", {**fields, "code_verifier": VERIFIER}).status_code, 400)
            return tokens

        def tool(access, name, arguments):
            return self.client.post(
                "/api/mcp/assistants",
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {access}",
            )

        first, second = connect(), connect()
        eligible = tool(first["access_token"], "list_assistants", {}).json()
        self.assertEqual(
            eligible["result"]["structuredContent"]["assistants"],
            [
                {"id": str(assistant.uuid), "name": assistant.name},
            ],
        )
        session = Session.objects.create(user=user, tenant=tenant, assistant=assistant, source=Session.Source.CHATGPT)
        question = Message.objects.create(session=session, sequence=1, role="user", content="Question")
        answer = Message.objects.create(session=session, sequence=2, role="assistant", content="Result [[source:a]]")
        run = Run.objects.create(
            session=session, tenant=tenant, input_message=question, output_message=answer, status=Run.Status.DONE
        )
        grant = ChatGPTGrant.objects.get(access_digest=digest(first["access_token"]))
        ChatGPTInvocation.objects.create(grant=grant, run=run)
        arguments = {"run_reference": str(run.uuid)}
        self.assertEqual(
            tool(first["access_token"], "get_run_result", arguments).json()["result"]["structuredContent"]["answer"],
            "Result",
        )
        self.assertTrue(tool(second["access_token"], "get_run_result", arguments).json()["result"]["isError"])

        auth = {"client_id": "example", "client_secret": "fixture-secret"}
        fields = {**auth, "grant_type": "refresh_token", "refresh_token": first["refresh_token"]}
        rotated = post("token", fields).json()
        self.assertEqual(post("token", fields).status_code, 400)
        self.assertEqual(tool(first["access_token"], "list_assistants", {}).status_code, 401)
        self.assertEqual(post("revoke", {**auth, "token": rotated["refresh_token"]}).status_code, 200)
        self.assertEqual(tool(rotated["access_token"], "list_assistants", {}).status_code, 401)
        member.auth_version += 1
        member.save(update_fields=["auth_version"])
        self.assertEqual(tool(second["access_token"], "list_assistants", {}).status_code, 401)

    def _completed_result(self, answer):
        """Return a callable for an authenticated MCP result lookup."""
        tenant = Tenant.objects.create(name="Results", slug="results")
        user = get_user_model().objects.create_user(username="result-member")
        member = TenantMembership.objects.create(tenant=tenant, user=user)
        node = runtime_node(name="Result node", labels={"chatgpt_read_only_v1": True})
        assistant = Assistant.objects.create(name="Results", slug="results", tenant=tenant, owner_user=user, lensnode=node)
        session = Session.objects.create(user=user, tenant=tenant, assistant=assistant, source=Session.Source.CHATGPT)
        question = Message.objects.create(session=session, sequence=1, role="user", content="Question")
        message = Message.objects.create(session=session, sequence=2, role="assistant", content=answer)
        run = Run.objects.create(
            session=session, tenant=tenant, input_message=question, output_message=message, status=Run.Status.DONE,
            citations=[{
                "id": "handbook",
                "path": "policy/handbook.md",
                "start_line": 2,
                "end_line": 4,
                "source": "One\nTwo\nThree",
                "revision": "test",
                "supports": "Fixture evidence",
            }],
        )
        access_token = "a" * 43
        expires = timezone.now() + timedelta(minutes=10)
        grant = ChatGPTGrant.objects.create(
            membership=member, membership_version=member.auth_version,
            client_id="example", resource=RESOURCE, assistants=[str(assistant.uuid)],
            access_digest=digest(access_token), refresh_digest=digest("refresh"),
            access_expires_at=expires, expires_at=expires,
        )
        ChatGPTInvocation.objects.create(grant=grant, run=run)

        def result(**arguments):
            response = self.client.post(
                "/api/mcp/assistants",
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "get_run_result",
                        "arguments": {"run_reference": str(run.uuid), **arguments},
                    },
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {access_token}",
            )
            self.assertEqual(response.status_code, 200)
            return response.json()["result"]

        return assistant, result

    def test_long_answers_offer_complete_continuation(self):
        """Clients can reconstruct a long answer after citation markers are removed."""
        expected = "甲" * 11999 + "🙂" + "乙" * 12000 + "End"
        _, result = self._completed_result("甲 [[source:policy/handbook.md]]" + expected[1:])
        first = result()["structuredContent"]
        self.assertIs(first.get("answer_truncated"), True)
        self.assertEqual(first["next_offset"], 12000)
        second = result(offset=first["next_offset"])["structuredContent"]
        self.assertIs(second["answer_truncated"], True)
        third = result(offset=second["next_offset"])["structuredContent"]
        self.assertIs(third["answer_truncated"], False)
        self.assertNotIn("next_offset", third)
        self.assertEqual(first["answer"] + second["answer"] + third["answer"], expected)
        for offset in (-1, True, 1.5, "12000", len(expected) + 1):
            with self.subTest(offset=offset):
                self.assertTrue(result(offset=offset)["isError"])

    def test_results_respect_current_citation_visibility(self):
        """Changing visibility also hides citations on already completed runs."""
        assistant, result = self._completed_result("Result [[source:policy/handbook.md]]")
        visible = result()["structuredContent"]
        self.assertEqual(visible["citations"], [{"path": "policy/handbook.md", "start_line": 2, "end_line": 4}])
        assistant.settings = {"features": {"citations": False}}
        assistant.save(update_fields=["settings"])
        hidden = result()
        self.assertEqual(hidden["structuredContent"]["answer"], "Result")
        self.assertEqual(hidden["structuredContent"]["citations"], [])
        self.assertNotIn("policy/handbook.md", hidden["content"][0]["text"])
