# Scheduled TestPlanIt quality report

Create a tenant automation named `测试质量日报` (or `TestPlanIt Quality Report`) with a direct general-chat assistant and a protected LensNode. Bind the approved `testplanit-quality-dashboard` package `c16d79433f04` and an enabled encrypted environment variable set owned by the same tenant. Existing chat bindings are unchanged. The node operator sets `LENS_TESTPLANIT_AUTOMATION_ORIGIN` and, when Jira is configured, `LENS_TESTPLANIT_JIRA_ORIGIN` to the exact service origins. `LENS_TESTPLANIT_GITHUB_PROXY` can route GitHub through the node's approved HTTPS proxy.

For this task, the node runs the approved package after verifying each file's name and content, using Python's isolated mode, with a fixed entry point, timeout and credential list. No agent receives the variables, supplies script arguments, or gets a shell. The node uses the JSON manifest to validate the report set, then uploads only the HTML dashboard and project reports. The renderer uses verbatim evidence where available and marks missing coverage and unconfirmed user impact. A fully unavailable TestPlanIt source or an incomplete set of deliverables fails the run.

When upgrading from a version that uploads the manifest, upgrade the backend before updating the dedicated node. The updated backend accepts old node output and exposes only HTML for TestPlanIt reports, including previously published reports.

The report uses the existing automation audience and notification settings. A trial does not publish. Verify a real occurrence through the tenant's report calendar before leaving the task enabled. To approve a new Skill revision, review the archive and update both package pins with a node rollout; a tenant upload alone cannot change the code run with credentials.
