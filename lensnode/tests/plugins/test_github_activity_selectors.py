from collections import Counter
from urllib.parse import parse_qs

import httpx
import pytest

from lensnode.plugin_package_loader import load_runtime_contract
from lensnode.plugin_runtime import PluginRuntimeError

GITHUB_RUNTIME = load_runtime_contract("github", "1.0.0")


def _execute(selectors, allowed_repositories, handler, token="github-secret", **budget):
    """Execute the public activity tool against a mocked GitHub boundary."""
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return GITHUB_RUNTIME.execute_tool(
            "github_activity_summary",
            client,
            {
                "repositories": selectors,
                "since": "2026-09-01T00:00:00Z",
                "until": "2026-09-02T23:59:59Z",
            },
            token,
            "https://github.com",
            {"__allowed_scope": {"repositories": allowed_repositories}},
            **budget,
        )


def _empty_activity(request, permitted_repositories):
    """Reject requests outside the expected repositories and return no activity."""
    if request.url.path == "/search/issues":
        query = parse_qs(request.url.query.decode())["q"][0]
        repository = next(part.removeprefix("repo:") for part in query.split() if part.startswith("repo:"))
        assert repository in permitted_repositories
        return httpx.Response(200, json={"total_count": 0, "items": [], "incomplete_results": False})
    segments = request.url.path.strip("/").split("/")
    if len(segments) == 3 and segments[0] == "repos":
        assert "/".join(segments[1:]) in permitted_repositories
        return httpx.Response(200, json={"has_issues": True})
    assert len(segments) == 4 and segments[0] == "repos"
    assert segments[-1] in {"commits", "pulls"}
    assert "/".join(segments[1:3]) in permitted_repositories
    return httpx.Response(200, json=[])


def test_owner_wildcard_discovers_organization_repositories_before_querying_activity():
    """An owner selector resolves concrete authorized repositories, never a literal star."""
    permitted = ["oneprolabs/a", "oneprolabs/b"]

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            return httpx.Response(
                200,
                json=[{"full_name": repository} for repository in [*permitted, "another/team"]],
            )
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/*"], ["*"], handler)

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["requested_selectors"] == ["oneprolabs/*"]
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["repositories_truncated"] is False
    assert result["coverage"]["discovery_errors"] == []


def test_concrete_repository_selection_needs_no_discovery():
    """A concrete selector queries the repository directly even under an unrestricted scope."""
    permitted = ["oneprolabs/a"]

    result = _execute(permitted, ["*"], lambda request: _empty_activity(request, permitted))

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["reasons"] == []


@pytest.mark.parametrize(
    ("selectors", "expected"),
    [
        (["oneprolabs/*"], ["oneprolabs/a", "oneprolabs/b"]),
        (["*"], ["oneprolabs/a", "oneprolabs/b", "other/c"]),
        (["oneprolabs/a", "oneprolabs/*"], ["oneprolabs/a", "oneprolabs/b"]),
    ],
)
def test_concrete_scope_expands_wildcards_locally_and_deduplicates(selectors, expected):
    """Finite authorization lists resolve locally without any discovery request."""
    allowed = ["oneprolabs/a", "oneprolabs/b", "other/c", "oneprolabs/a"]

    result = _execute(selectors, allowed, lambda request: _empty_activity(request, expected))

    assert [item["repository"] for item in result["repositories"]] == expected
    assert result["coverage"]["resolved_repositories"] == expected
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["repositories_truncated"] is False
    assert result["coverage"]["discovery_errors"] == []


def test_all_selector_discovers_all_token_visible_repositories():
    """An unrestricted selector covers every owner visible to the connection's token."""
    permitted = ["oneprolabs/a", "other/b"]

    def handler(request):
        if request.url.path == "/user/repos":
            assert "github-secret" in request.headers["authorization"]
            return httpx.Response(200, json=[{"full_name": name} for name in [*permitted, permitted[0]]])
        return _empty_activity(request, permitted)

    result = _execute(["*"], ["*"], handler)

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["requested_selectors"] == ["*"]
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_complete"] is True


def test_all_selector_also_preserves_an_explicit_external_owner_selector():
    """Token-visible repositories and a public external org form a union."""
    permitted = ["oneprolabs/a", "external/b"]
    discovery_paths = []

    def handler(request):
        if request.url.path in {"/user/repos", "/orgs/external/repos"}:
            discovery_paths.append(request.url.path)
            repository = permitted[0] if request.url.path == "/user/repos" else permitted[1]
            return httpx.Response(200, json=[{"full_name": repository}])
        return _empty_activity(request, permitted)

    result = _execute(["*", "external/*"], ["*"], handler)

    assert discovery_paths == ["/user/repos", "/orgs/external/repos"]
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["source_coverage_complete"] is True


def test_authenticated_personal_owner_unions_public_and_token_visible_private_repositories():
    """Authentication preserves external public repos and supplements private access."""
    permitted = ["developer/public", "developer/private"]

    def handler(request):
        if request.url.path == "/orgs/developer/repos":
            return httpx.Response(404, json={})
        if request.url.path == "/users/developer/repos":
            return httpx.Response(200, json=[{"full_name": permitted[0]}])
        if request.url.path == "/user/repos":
            return httpx.Response(200, json=[{"full_name": name} for name in [*permitted, "other/a"]])
        return _empty_activity(request, permitted)

    result = _execute(["developer/*"], ["*"], handler)

    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["source_coverage_complete"] is True


def test_owner_discovery_follows_pages_and_queries_more_than_fifty_repositories():
    """Discovery reaches later pages and queries every selected repository above the old limit."""
    permitted = [f"oneprolabs/repo-{number:03d}" for number in range(61)]
    first_page = [*permitted[:60], *(f"other/repo-{number:03d}" for number in range(40))]
    pages_seen = []

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            query = parse_qs(request.url.query.decode())
            assert query["per_page"] == ["100"]
            page = int(query.get("page", ["1"])[0])
            pages_seen.append(page)
            assert page in {1, 2}
            repositories = first_page if page == 1 else permitted[60:]
            headers = (
                {"Link": '<https://api.github.com/orgs/oneprolabs/repos?per_page=100&page=2>; rel="next"'}
                if page == 1
                else {}
            )
            return httpx.Response(200, json=[{"full_name": name} for name in repositories], headers=headers)
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/*"], ["*"], handler)

    assert pages_seen == [1, 2]
    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["repositories_truncated"] is False
    assert result["coverage"]["reasons"] == []


def test_owner_wildcard_in_connection_scope_is_rejected_before_network_access():
    """Connection authorization supports finite repositories or a global star only."""
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[])

    with pytest.raises(PluginRuntimeError):
        _execute(["*"], ["oneprolabs/*"], handler)

    assert requests == []


def test_concrete_unauthorized_repository_is_rejected_before_network_access():
    """Explicitly requesting an unauthorized repository must not trigger an HTTP request."""
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[])

    with pytest.raises(PluginRuntimeError):
        _execute(["other/private"], ["oneprolabs/a"], handler)

    assert requests == []


def test_anonymous_owner_selector_discovers_public_organization_repositories():
    """Anonymous owner discovery uses the public org endpoint and no Authorization header."""
    permitted = ["oneprolabs/a", "oneprolabs/b"]

    def handler(request):
        assert "authorization" not in request.headers
        if request.url.path == "/orgs/oneprolabs/repos":
            return httpx.Response(200, json=[{"full_name": name} for name in permitted])
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/*"], ["*"], handler, token="")

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["discovery_complete"] is True


@pytest.mark.parametrize("token", ["github-secret", ""])
def test_personal_owner_selector_uses_credential_visible_or_public_repositories(token):
    """Personal owner discovery preserves private token access or public anonymous access."""
    permitted = ["developer/a"]
    discovery_paths = []

    def handler(request):
        if request.url.path == "/orgs/developer/repos":
            discovery_paths.append(request.url.path)
            return httpx.Response(404, json={"message": "Not Found"})
        if request.url.path == "/users/developer/repos":
            discovery_paths.append(request.url.path)
            return httpx.Response(200, json=[{"full_name": name} for name in permitted])
        if token and request.url.path == "/user/repos":
            discovery_paths.append(request.url.path)
            return httpx.Response(200, json=[])
        return _empty_activity(request, permitted)

    result = _execute(["developer/*"], ["*"], handler, token=token)

    expected_paths = ["/orgs/developer/repos", "/users/developer/repos"]
    if token:
        expected_paths.append("/user/repos")
    assert discovery_paths == expected_paths
    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["discovery_errors"] == []


def test_anonymous_all_selector_requires_authentication_without_network_access():
    """Anonymous access has no enumerable universe of all public GitHub repositories."""
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[])

    with pytest.raises(PluginRuntimeError, match="GITHUB_AUTHENTICATION_REQUIRED"):
        _execute(["*"], ["*"], handler, token="")

    assert requests == []


def test_discovery_failure_preserves_explicit_repository_and_reports_incomplete_coverage():
    """A failed wildcard discovery remains visible while explicit activity still returns."""
    permitted = ["oneprolabs/a"]

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            raise httpx.ReadTimeout("slow", request=request)
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/a", "oneprolabs/*"], ["*"], handler)

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_complete"] is False
    assert result["coverage"]["repositories_truncated"] is True
    assert result["coverage"]["discovery_errors"] == [
        {"selector": "oneprolabs/*", "error": "GITHUB_REQUEST_FAILED"},
    ]
    assert "discovery_failed" in result["coverage"]["reasons"]


def test_owner_selector_with_no_authorized_match_reports_complete_empty_coverage():
    """A finite scope with no matching owner produces an empty result without network access."""
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[])

    result = _execute(["oneprolabs/*"], ["other/a"], handler)

    assert result["ok"] is True
    assert result["repositories"] == []
    assert result["coverage"]["resolved_repositories"] == []
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["repositories_truncated"] is False
    assert requests == []


def test_anonymous_all_selector_with_finite_scope_needs_no_authentication():
    """A finite authorized list remains enumerable without a token."""
    permitted = ["oneprolabs/a", "other/b"]

    def handler(request):
        assert "authorization" not in request.headers
        return _empty_activity(request, permitted)

    result = _execute(["*"], permitted, handler, token="")

    assert [item["repository"] for item in result["repositories"]] == permitted
    assert result["coverage"]["discovery_complete"] is True


def test_repository_limit_is_exposed_in_coverage_instead_of_silently_dropping_repositories():
    """A bounded activity result identifies the repositories queried and the truncation reason."""
    allowed = [f"oneprolabs/repo-{number:03d}" for number in range(501)]
    selected = allowed[:500]

    result = _execute(["oneprolabs/*"], allowed, lambda request: _empty_activity(request, selected))

    assert [item["repository"] for item in result["repositories"]] == selected
    assert result["coverage"]["resolved_repositories"] == selected
    assert result["coverage"]["discovery_complete"] is True
    assert result["coverage"]["repositories_truncated"] is True
    assert "repository_limit" in result["coverage"]["reasons"]


def test_dynamic_repository_limit_marks_unfinished_discovery():
    """A dynamic selection above the bound discloses the unknown remaining tail."""

    repositories = [f"oneprolabs/repo-{number:03d}" for number in range(501)]
    selected = repositories[:500]

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            page = int(parse_qs(request.url.query.decode())["page"][0])
            return httpx.Response(
                200, json=[{"full_name": name} for name in repositories[(page - 1) * 100 : page * 100]]
            )
        return _empty_activity(request, selected)

    result = _execute(["oneprolabs/*"], ["*"], handler)

    assert len(result["repositories"]) == 500
    assert result["coverage"]["discovery_complete"] is False
    assert result["repositories_truncated"] is True
    assert result["source_coverage_complete"] is False
    assert result["coverage"]["reasons"] == ["repository_limit"]


def test_discovery_page_limit_marks_an_unresolved_owner_as_partial():
    """Exhausting discovery pages must not turn an unknown owner selection into empty success."""

    pages = []

    def handler(request):
        assert request.url.path == "/users/oneprolabs/repos"
        page = int(parse_qs(request.url.query.decode())["page"][0])
        pages.append(page)
        return httpx.Response(200, json=[{"full_name": f"other/repo-{page}-{i}"} for i in range(100)])

    result = _execute(
        ["oneprolabs/*"],
        ["*"],
        lambda request: (
            httpx.Response(404, json={}) if request.url.path == "/orgs/oneprolabs/repos" else handler(request)
        ),
    )

    assert pages == list(range(1, 21))
    assert result["repositories"] == []
    assert result["coverage"]["discovery_complete"] is False
    assert result["coverage"]["reasons"] == ["discovery_page_limit"]
    assert result["source_coverage_complete"] is False


def test_later_discovery_failure_retains_earlier_repositories():
    """A denied later page preserves verified repositories and the discovery error."""

    permitted = [f"oneprolabs/repo-{number:03d}" for number in range(100)]

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            page = int(parse_qs(request.url.query.decode())["page"][0])
            if page == 2:
                return httpx.Response(403, json={"message": "denied"})
            return httpx.Response(200, json=[{"full_name": name} for name in permitted])
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/*"], ["*"], handler)

    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["discovery_errors"] == [{"selector": "oneprolabs/*", "error": "GITHUB_ACCESS_DENIED"}]
    assert result["source_coverage_complete"] is False


def test_repeated_discovery_page_does_not_claim_complete_coverage():
    """A provider ignoring page numbers cannot trap discovery or claim full coverage."""

    permitted = [f"oneprolabs/repo-{number:03d}" for number in range(100)]

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            return httpx.Response(200, json=[{"full_name": name} for name in permitted])
        return _empty_activity(request, permitted)

    result = _execute(["oneprolabs/*"], ["*"], handler)

    assert result["coverage"]["resolved_repositories"] == permitted
    assert result["coverage"]["reasons"] == ["discovery_stalled"]
    assert result["source_coverage_complete"] is False


def test_all_activity_failures_retain_repository_error_details():
    """Unavailable repositories are explicit gaps rather than an empty complete report."""

    result = _execute(["oneprolabs/a"], ["*"], lambda request: httpx.Response(403, json={"message": "denied"}))

    assert result["source_coverage_complete"] is False
    assert result["repositories"][0]["errors"] == {
        "commits": "GITHUB_ACCESS_DENIED",
        "pull_requests": "GITHUB_ACCESS_DENIED",
        "issues": "GITHUB_ACCESS_DENIED",
    }


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("denied_field", ["updated", "created", "closed"])
def test_issue_access_denied_is_a_gap_without_discarding_collected_activity(status, denied_field):
    """Inaccessible queries leave a gap while other queries still contribute evidence."""

    permitted = ["oneprolabs/devify-home"]

    def handler(request):
        if request.url.path != "/search/issues":
            return _empty_activity(request, permitted)
        query = parse_qs(request.url.query.decode())["q"][0]
        if f" {denied_field}:" in query:
            return httpx.Response(status, json={"message": "denied"})
        return httpx.Response(
            200,
            json={
                "total_count": 1,
                "incomplete_results": False,
                "items": [{"number": 10, "title": "Visible issue", "updated_at": "2026-09-02T08:00:00Z"}],
            },
        )

    result = _execute(permitted, permitted, handler)

    repository = result["repositories"][0]
    assert repository["errors"]["issues"] == "GITHUB_ACCESS_DENIED"
    assert [item["number"] for item in repository["issues"]] == [10]
    assert repository["issue_coverage"][denied_field] == "access_denied"
    assert repository["possibly_truncated"]["issues"] is True
    assert result["source_coverage_complete"] is False


@pytest.mark.parametrize(
    "status,headers,error",
    [
        (429, {}, "GITHUB_RATE_LIMITED"),
        (403, {}, "GITHUB_RATE_LIMITED"),
        (403, {"X-RateLimit-Remaining": "0"}, "GITHUB_RATE_LIMITED"),
        (403, {"Retry-After": "60"}, "GITHUB_RATE_LIMITED"),
        (500, {}, "GITHUB_REQUEST_FAILED"),
    ],
)
def test_issue_errors_other_than_access_denied_remain_coverage_gaps(monkeypatch, status, headers, error):
    """Skipping issue permissions must not conceal rate limits or provider failures."""

    permitted = ["oneprolabs/devify-deploy"]
    clock = [1000.0]
    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def sleep(delay):
        clock[0] += delay

    monkeypatch.setattr("time.sleep", sleep)

    def handler(request):
        if request.url.path == "/search/issues":
            return httpx.Response(
                status, headers=headers, json={"message": "You have exceeded a secondary rate limit."},
            )
        return _empty_activity(request, permitted)

    result = _execute(permitted, permitted, handler)

    assert result["repositories"][0]["errors"] == {"issues": error}
    assert result["source_coverage_complete"] is False


@pytest.mark.parametrize("field", ["updated", "created", "closed"])
@pytest.mark.parametrize("recovers", [True, False])
def test_incomplete_issue_search_is_retried_before_declaring_a_coverage_gap(monkeypatch, field, recovers):
    """HTTP 200 search timeouts may recover, while persistent incomplete results stay explicit."""

    permitted = ["oneprolabs/a"]
    attempts = []
    delays = []
    monkeypatch.setattr("time.sleep", delays.append)

    def handler(request):
        if request.url.path != "/search/issues":
            return _empty_activity(request, permitted)
        query = parse_qs(request.url.query.decode())["q"][0]
        if f" {field}:" not in query:
            return _empty_activity(request, permitted)
        attempts.append(query)
        incomplete = not recovers or len(attempts) == 1
        return httpx.Response(200, json={
            "total_count": 1,
            "incomplete_results": incomplete,
            "items": [{"number": 10, "title": "Visible issue", "updated_at": "2026-09-02T08:00:00Z"}],
        })

    result = _execute(permitted, permitted, handler)

    assert len(attempts) == (2 if recovers else 5)
    assert delays == ([0.25] if recovers else [0.25, 0.5])
    assert result["source_coverage_complete"] is recovers
    repository = result["repositories"][0]
    assert [item["number"] for item in repository["issues"]] == [10]
    assert repository["possibly_truncated"]["issues"] is not recovers


@pytest.mark.parametrize("field,status", [
    ("updated", 403), ("created", 403), ("closed", 403),
    ("updated", 502), ("created", 502), ("closed", 502),
    ("updated", "invalid_json"), ("updated", "invalid_schema"), ("updated", "timeout"),
])
def test_failed_search_retry_preserves_observed_partial_items_and_the_gap(monkeypatch, field, status):
    """A failed retry cannot erase an earlier partial page or turn it into complete coverage."""

    permitted = ["oneprolabs/a"]
    attempts = []
    monkeypatch.setattr("time.sleep", lambda delay: None)

    def handler(request):
        if request.url.path != "/search/issues":
            return _empty_activity(request, permitted)
        query = parse_qs(request.url.query.decode())["q"][0]
        if f" {field}:" not in query:
            return _empty_activity(request, permitted)
        attempts.append(query)
        if len(attempts) > 1:
            if status == "invalid_json":
                return httpx.Response(200, content=b"invalid JSON")
            if status == "invalid_schema":
                return httpx.Response(200, json={"total_count": 0, "incomplete_results": False, "items": None})
            if status == "timeout":
                raise httpx.ReadTimeout("Temporary timeout", request=request)
            return httpx.Response(status, json={"message": "unavailable"})
        return httpx.Response(200, json={
            "total_count": 1,
            "incomplete_results": True,
            "items": [{"number": 10, "title": "Visible issue", "updated_at": "2026-09-02T08:00:00Z"}],
        })

    result = _execute(permitted, permitted, handler)

    assert len(attempts) > 1
    assert result["source_coverage_complete"] is False
    repository = result["repositories"][0]
    assert [item["number"] for item in repository["issues"]] == [10]
    assert repository["possibly_truncated"]["issues"] is True


def test_shared_pool_does_not_wait_for_a_slow_repository_batch(monkeypatch):
    import threading

    module = GITHUB_RUNTIME.execute_tool.__globals__
    later_repository_started = threading.Event()
    active = 0
    peak = 0
    lock = threading.Lock()
    repositories = [f'owner/repo{index}' for index in range(51)]

    def resource(client, repository, kind, *args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            if repository == repositories[0] and kind == 'commits':
                assert later_repository_started.wait(3), 'Later repositories were blocked behind a batch barrier'
            if repository == repositories[-1]:
                later_repository_started.set()
            return [], False, {"issue_coverage": {}} if kind == "issues" else {}
        finally:
            with lock:
                active -= 1

    monkeypatch.setitem(module, '_activity_resource', resource)
    result = _execute(['*'], repositories, lambda request: pytest.fail('Finite scope needs no discovery'))
    assert result['source_coverage_complete'] is True
    assert [item['repository'] for item in result['repositories']] == repositories
    assert 1 <= peak <= 8
    assert all(set(item['resource_duration_ms']) == {'commits', 'pull_requests', 'issues'}
               for item in result['repositories'])
    assert result['performance']['total_ms'] >= result['performance']['discovery_ms']


@pytest.mark.parametrize("disabled", [True, False])
def test_explicitly_disabled_issues_are_distinct_from_a_successful_empty_search(disabled):
    """Only explicit repository metadata can turn denied search into disabled coverage."""
    permitted = ["oneprolabs/a"]

    def handler(request):
        if request.url.path == "/repos/oneprolabs/a":
            assert disabled
            return httpx.Response(200, json={"has_issues": False})
        if request.url.path == "/search/issues" and disabled:
            return httpx.Response(403, json={"message": "denied"})
        return _empty_activity(request, permitted)

    result = _execute(permitted, permitted, handler)
    assert result["source_coverage_complete"] is True
    repository = result["repositories"][0]
    assert repository["issues"] == []
    assert set(repository["issue_coverage"].values()) == ({"disabled"} if disabled else {"empty"})


def test_discovery_wait_does_not_start_new_activity_after_the_budget_expires(monkeypatch):
    """Discovery and activity queries spend time against the same deadline."""
    clock = [1000.0]
    requests = []
    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def handler(request):
        requests.append(request.url.path)
        if request.url.path == "/orgs/oneprolabs/repos":
            clock[0] += 5
            return httpx.Response(200, json=[{"full_name": "oneprolabs/new"}])
        pytest.fail("The plugin started repository activity after the deadline")

    result = _execute(["oneprolabs/a", "oneprolabs/*"], ["*"], handler, run_deadline=1004)
    assert requests == ["/orgs/oneprolabs/repos"]
    assert result["source_coverage_complete"] is False
    assert result["coverage"]["resolved_repositories"] == ["oneprolabs/a"]
    assert set(result["repositories"][0]["issue_coverage"].values()) == {"budget_exhausted"}


def test_transient_discovery_failure_resumes_the_missing_page_only(monkeypatch):
    """Preserve the repositories and activity already collected before discovery failed."""
    first_page = [f"oneprolabs/repo-{number}" for number in range(100)]
    last_repo = "oneprolabs/new"
    allowed = [*first_page, last_repo]
    pages = []
    activities = []
    monkeypatch.setattr("time.sleep", lambda _: None)

    def handler(request):
        if request.url.path == "/orgs/oneprolabs/repos":
            page = int(request.url.params["page"])
            pages.append(page)
            if page == 2 and len(pages) <= 5:
                return httpx.Response(503)
            return httpx.Response(200, json=[
                {"full_name": name} for name in (first_page if page == 1 else [last_repo])
            ])
        activities.append((request.url.path, request.url.params.get("q")))
        return _empty_activity(request, allowed)

    completed = _execute(["oneprolabs/*"], ["*"], handler)
    assert pages == [1, 2, 2, 2, 2, 2]
    assert len(activities) == len(set(activities)) == 5 * len(allowed)
    assert completed["coverage"]["resolved_repositories"] == allowed
    assert completed["source_coverage_complete"] is True


def test_supplement_overflow_keeps_prior_records_and_other_successful_repairs(monkeypatch):
    """Fit new rows in the remaining budget without restoring stale query errors."""
    permitted = ["oneprolabs/a", "oneprolabs/b"]
    closed_requests = dict.fromkeys(permitted, 0)
    monkeypatch.setattr("time.sleep", lambda _: None)

    def handler(request):
        if request.url.path != "/search/issues":
            return _empty_activity(request, permitted)
        selector, _, qualifier = request.url.params["q"].split()
        repository = selector.removeprefix("repo:")
        field = qualifier.split(":")[0]
        page = int(request.url.params["page"])
        if field == "closed" and page == 1:
            closed_requests[repository] += 1
            if closed_requests[repository] <= (4 if repository == permitted[1] else 3):
                return httpx.Response(503)
        numbers = []
        if repository == permitted[0]:
            numbers = range(171, 301) if field == "closed" else range(1, 171)
        items = [
            {"number": number, "title": "x" * 300, "labels": ["x" * 240] * 16, f"{field}_at": "2026-09-02T08:00:00Z"}
            for number in numbers[(page - 1) * 50:page * 50]
        ]
        return httpx.Response(200, json={"total_count": len(numbers), "items": items, "incomplete_results": False})

    result = _execute(permitted, permitted, handler, max_bytes=900_000)
    projected = GITHUB_RUNTIME.project_tool_result("github_activity_summary", result, 900_000)
    assert closed_requests == {permitted[0]: 4, permitted[1]: 5}
    assert projected["_evidence"]["complete"] is False
    first, second = projected["repositories"]
    assert [item["number"] for item in first["issues"][:170]] == list(range(1, 171))
    assert 170 < len(first["issues"]) < 300
    assert first["issue_coverage"]["closed"] == "result_truncated"
    assert second["issue_coverage"]["closed"] == "empty"
    assert all("errors" not in group for group in (first, second))


def test_search_rate_limit_is_shared_across_repository_workers(monkeypatch):
    """Only already-started searches may reach GitHub after a shared bucket is throttled."""
    permitted = [f"oneprolabs/repo-{number}" for number in range(20)]
    search_requests, rest_requests = [], []
    monkeypatch.setattr("time.monotonic", lambda: 1000.0)

    def sleep(_):
        pytest.fail("The provider's wait exceeds the remaining Run budget")

    monkeypatch.setattr("time.sleep", sleep)

    def handler(request):
        if request.url.path == "/search/issues":
            search_requests.append(request.url.params["q"])
            return httpx.Response(429, headers={"Retry-After": "60", "X-RateLimit-Resource": "search"})
        rest_requests.append(request.url.path)
        return _empty_activity(request, permitted)

    result = _execute(permitted, permitted, handler, run_deadline=1020)
    assert 1 <= len(search_requests) <= 8
    assert set(rest_requests) == {f"/repos/{repo}/{kind}" for repo in permitted for kind in ("commits", "pulls")}
    assert result["source_coverage_complete"] is False
    assert all(set(group["issue_coverage"].values()) == {"rate_limited"} for group in result["repositories"])

    fresh = _execute(permitted, permitted, lambda request: _empty_activity(request, permitted), run_deadline=1020)
    assert fresh["source_coverage_complete"] is True


def test_transport_error_during_supplemental_search_retry_recovers(monkeypatch):
    """Stale pooled connections after a rate-limit wait are retried within the Run budget."""
    permitted = ["oneprolabs/a"]
    clock = [1000.0]
    waits = []
    updated_attempts = []

    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def sleep(delay):
        waits.append(delay)
        clock[0] += delay

    monkeypatch.setattr("time.sleep", sleep)

    def handler(request):
        if request.url.path != "/search/issues":
            return _empty_activity(request, permitted)
        if clock[0] < 1005.0:
            return httpx.Response(429, headers={"Retry-After": "5"})
        if " updated:" in request.url.params["q"]:
            updated_attempts.append(clock[0])
            if len(updated_attempts) == 1:
                raise httpx.RemoteProtocolError("Server disconnected", request=request)
        return httpx.Response(200, json={"total_count": 0, "items": [], "incomplete_results": False})

    result = _execute(permitted, permitted, handler, run_deadline=1060)

    assert waits == [5.0, 0.25]
    assert len(updated_attempts) == 2
    assert result["source_coverage_complete"] is True
    assert result["repositories"][0]["issue_coverage"] == {
        "updated": "empty",
        "created": "empty",
        "closed": "empty",
    }


@pytest.mark.parametrize("outcome", ["empty", "request_failed", "deadline"])
def test_final_search_repair_only_retries_the_remaining_gap(monkeypatch, outcome):
    """Only a successful response can close a gap left by the first supplemental pass."""
    repository = "oneprolabs/a"
    clock = [1000.0]
    waits, updated_attempts = [], []
    requests = Counter()
    monkeypatch.setattr("time.monotonic", lambda: clock[0])

    def sleep(delay):
        waits.append(delay)
        clock[0] += delay

    monkeypatch.setattr("time.sleep", sleep)

    def handler(request):
        if request.url.path == "/search/issues":
            field = request.url.params["q"].split()[2].split(":")[0]
            requests[field] += 1
            if field == "updated":
                updated_attempts.append(clock[0])
                if requests[field] == 1:
                    return httpx.Response(429, headers={"Retry-After": "5"})
                if requests[field] == 2 or outcome != "empty":
                    return httpx.Response(503, headers={"Retry-After": "2"})
        else:
            requests[request.url.path] += 1
        return _empty_activity(request, [repository])

    deadline = 1007 if outcome == "deadline" else 1060
    result = _execute([repository], [repository], handler, run_deadline=deadline)

    assert waits == ([5.0] if outcome == "deadline" else [5.0, 2.0])
    assert updated_attempts == ([1000.0, 1005.0] if outcome == "deadline" else [1000.0, 1005.0, 1007.0])
    assert requests == {
        f"/repos/{repository}/commits": 1,
        f"/repos/{repository}/pulls": 1,
        "updated": len(updated_attempts),
        "created": 1,
        "closed": 1,
    }
    group = result["repositories"][0]
    assert group["issues"] == []
    assert group["issue_coverage"] == {
        "updated": "empty" if outcome == "empty" else "request_failed",
        "created": "empty",
        "closed": "empty",
    }
    assert group.get("errors") == (None if outcome == "empty" else {"issues": "GITHUB_REQUEST_FAILED"})
    assert result["source_coverage_complete"] is (outcome == "empty")


def test_final_search_repair_resumes_the_missing_page(monkeypatch):
    """A resumed qualifier retains its prior pages and deduplicates overlapping results."""
    permitted = ["oneprolabs/a"]
    pages = []
    monkeypatch.setattr("time.sleep", lambda _: None)

    def handler(request):
        if request.url.path != "/search/issues" or " updated:" not in request.url.params["q"]:
            return _empty_activity(request, permitted)
        page = int(request.url.params["page"])
        pages.append(page)
        if page == 2 and len(pages) <= 5:
            return httpx.Response(503)
        return httpx.Response(200, json={
            "total_count": 2,
            "incomplete_results": False,
            "items": [
                {"number": number, "updated_at": "2026-09-02T08:00:00Z"}
                for number in range(1, page + 1)
            ],
        })

    result = _execute(permitted, permitted, handler)

    assert pages == [1, 2, 2, 2, 2, 2]
    assert result["source_coverage_complete"] is True
    assert result["repositories"][0]["issue_coverage"]["updated"] == "complete"
    assert [issue["number"] for issue in result["repositories"][0]["issues"]] == [1, 2]


@pytest.mark.parametrize("remaining,recovers", [(89, False), (120, True)])
def test_long_search_backoff_uses_the_run_deadline(monkeypatch, remaining, recovers):
    """Wait beyond the generic GET limit when the activity Run has time to recover."""
    permitted = ["oneprolabs/a"]
    clock = [1000.0]
    waits, searches = [], []
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    monkeypatch.setattr("time.time", lambda: clock[0])

    def sleep(delay):
        waits.append(delay)
        clock[0] += delay

    monkeypatch.setattr("time.sleep", sleep)

    def handler(request):
        if request.url.path == "/search/issues":
            searches.append(request.url.params["q"].split()[2].split(":")[0])
            if clock[0] < 1090:
                assert len(searches) == 1, "GitHub was queried before Retry-After elapsed"
                return httpx.Response(429, headers={"Retry-After": "90"})
        return _empty_activity(request, permitted)

    result = _execute(permitted, permitted, handler, run_deadline=1000 + remaining)
    assert waits == ([90.0] if recovers else [])
    assert searches == (["updated", "updated", "created", "closed"] if recovers else ["updated"])
    assert result["source_coverage_complete"] is recovers
    expected = "empty" if recovers else "rate_limited"
    assert set(result["repositories"][0]["issue_coverage"].values()) == {expected}
