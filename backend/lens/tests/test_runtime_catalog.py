"""Validate declarative runtime descriptors, registration, and profile policies."""

from uuid import UUID

from django.test import SimpleTestCase

from lens.runtime_catalog import (
    ACP_REPORT,
    CODEX,
    CODEX_CONNECTION,
    DEEP_AGENTS,
    DEFAULT_CONNECTION,
    INSTANCE_MANAGED,
    PLATFORM_MANAGED,
    TESTPLANIT,
    TESTPLANIT_REPORT,
    ExecutionProfilePolicy,
    RuntimeDescriptor,
    SubscriptionPolicy,
    allows_query_rewrite,
    automation_profiles,
    default_runtime_descriptor,
    execution_profile_for_runtime,
    execution_profile_for_snapshot,
    get_runtime_descriptor,
    missing_platform_model_error,
    profile_policies,
    register_runtime,
    registered_runtimes,
    resolve_execution_profile,
    runtime_automation_report_kind,
    runtime_catalog,
    runtime_descriptor,
    subscription_descriptor,
    supports_model_source,
    unregister_runtime,
)


class RuntimeCatalogBuiltinTests(SimpleTestCase):
    def test_builtin_descriptors_keep_their_display_and_connection_contracts(self):
        catalog = runtime_catalog()
        self.assertEqual([item["runtime_id"] for item in catalog], [DEEP_AGENTS, CODEX])
        self.assertEqual(
            catalog,
            [runtime_descriptor(DEEP_AGENTS), runtime_descriptor(CODEX)],
        )
        self.assertEqual(default_runtime_descriptor().runtime_id, DEEP_AGENTS)
        self.assertEqual(runtime_descriptor(DEEP_AGENTS)["icon"], "workflow")
        self.assertEqual(runtime_descriptor(CODEX)["icon"], "codex")
        self.assertEqual(get_runtime_descriptor(DEEP_AGENTS).connection_uuid, DEFAULT_CONNECTION)
        self.assertEqual(get_runtime_descriptor(CODEX).connection_uuid, CODEX_CONNECTION)
        self.assertEqual(DEFAULT_CONNECTION, UUID("00000000-0000-4000-8000-000000000001"))
        self.assertEqual(CODEX_CONNECTION, UUID("00000000-0000-4000-8000-000000000002"))
        internal = get_runtime_descriptor(TESTPLANIT)
        self.assertFalse(internal.selectable)
        self.assertIsNone(internal.connection_uuid)
        self.assertNotIn(TESTPLANIT, [item["runtime_id"] for item in catalog])
        self.assertEqual(runtime_descriptor(TESTPLANIT)["name"], "TestPlanIt")

    def test_builtin_policy_helpers_follow_declarations(self):
        self.assertTrue(supports_model_source(CODEX, PLATFORM_MANAGED))
        self.assertTrue(supports_model_source(CODEX, INSTANCE_MANAGED))
        self.assertFalse(supports_model_source(DEEP_AGENTS, INSTANCE_MANAGED))
        self.assertEqual(missing_platform_model_error(CODEX), "ACP_MODEL_REQUIRED")
        self.assertIsNone(missing_platform_model_error(DEEP_AGENTS))
        self.assertEqual(subscription_descriptor().runtime_id, CODEX)
        self.assertEqual(
            automation_profiles(),
            {ACP_REPORT, TESTPLANIT_REPORT},
        )
        self.assertEqual(execution_profile_for_runtime(CODEX), ACP_REPORT)
        self.assertIsNone(execution_profile_for_runtime(DEEP_AGENTS))
        self.assertEqual(
            execution_profile_for_snapshot({"agent_runtime": {"runtime_id": CODEX}}),
            ACP_REPORT,
        )
        self.assertEqual(
            execution_profile_for_snapshot({"agent_runtime": {"runtime_id": DEEP_AGENTS}}),
            None,
        )
        self.assertEqual(
            execution_profile_for_snapshot(
                {
                    "agent_runtime": {"runtime_id": DEEP_AGENTS},
                    "testplanit_automation_v1": True,
                }
            ),
            TESTPLANIT_REPORT,
        )
        self.assertEqual(runtime_automation_report_kind(TESTPLANIT), "testplanit")
        self.assertIsNone(runtime_automation_report_kind(CODEX))
        self.assertFalse(allows_query_rewrite(TESTPLANIT))
        self.assertTrue(allows_query_rewrite(DEEP_AGENTS))
        self.assertFalse(allows_query_rewrite(DEEP_AGENTS, {"testplanit_automation_v1": True}))


class RuntimeCatalogValidationTests(SimpleTestCase):
    def test_descriptor_rejects_invalid_identity_and_display_fields(self):
        with self.assertRaisesMessage(ValueError, "Invalid runtime_id"):
            RuntimeDescriptor(runtime_id="Invalid Runtime", name="Invalid")
        with self.assertRaisesMessage(ValueError, "Runtime name"):
            RuntimeDescriptor(runtime_id="valid-runtime", name="")
        with self.assertRaisesMessage(ValueError, "Runtime icon"):
            RuntimeDescriptor(runtime_id="valid-runtime", name="Valid", icon="")
        with self.assertRaisesMessage(ValueError, "Runtime model_modes"):
            RuntimeDescriptor(runtime_id="valid-runtime", name="Valid", model_modes=("unknown",))
        with self.assertRaisesMessage(ValueError, "Runtime model_modes"):
            RuntimeDescriptor(
                runtime_id="valid-runtime",
                name="Valid",
                model_modes=(PLATFORM_MANAGED, PLATFORM_MANAGED),
            )
        with self.assertRaisesMessage(ValueError, "Unsupported runtime API version"):
            RuntimeDescriptor(runtime_id="valid-runtime", name="Valid", api_version=1)
        with self.assertRaisesMessage(ValueError, "query_rewrite"):
            RuntimeDescriptor(runtime_id="valid-runtime", name="Valid", query_rewrite="yes")

    def test_descriptor_rejects_internal_and_policy_contradictions(self):
        with self.assertRaisesMessage(ValueError, "internal runtime cannot be the default"):
            RuntimeDescriptor(runtime_id="internal-runtime", name="Internal", selectable=False, default=True)
        with self.assertRaisesMessage(ValueError, "internal runtime cannot own a built-in connection"):
            RuntimeDescriptor(
                runtime_id="internal-runtime",
                name="Internal",
                selectable=False,
                connection_uuid=UUID("00000000-0000-4000-8000-000000000099"),
            )
        with self.assertRaisesMessage(ValueError, "Only an internal runtime may override"):
            RuntimeDescriptor(
                runtime_id="selectable-runtime",
                name="Selectable",
                execution_profiles=(ExecutionProfilePolicy("override", overrides_connection=True),),
            )
        with self.assertRaisesMessage(ValueError, "internal runtime cannot declare a subscription"):
            RuntimeDescriptor(
                runtime_id="internal-runtime",
                name="Internal",
                selectable=False,
                subscription=SubscriptionPolicy(),
            )
        with self.assertRaisesMessage(ValueError, "Subscription model_mode"):
            RuntimeDescriptor(
                runtime_id="subscription-runtime",
                name="Subscription",
                model_modes=(PLATFORM_MANAGED,),
                subscription=SubscriptionPolicy(),
            )
        with self.assertRaisesMessage(ValueError, "automation execution profile"):
            RuntimeDescriptor(
                runtime_id="report-runtime",
                name="Report",
                automation_report_kind="report",
            )
        with self.assertRaisesMessage(ValueError, "Runtime execution profile names must be unique"):
            RuntimeDescriptor(
                runtime_id="profile-runtime",
                name="Profile",
                execution_profiles=(
                    ExecutionProfilePolicy("custom_report"),
                    ExecutionProfilePolicy("custom_report"),
                ),
            )

    def test_policy_values_validate_their_declarations(self):
        with self.assertRaisesMessage(ValueError, "Execution profile name"):
            ExecutionProfilePolicy("")
        with self.assertRaisesMessage(ValueError, "Unknown runtime profile"):
            ExecutionProfilePolicy("custom_report", runtime_profile="unknown")
        with self.assertRaisesMessage(ValueError, "Unknown required capability"):
            ExecutionProfilePolicy("custom_report", requires_capability="unknown")
        with self.assertRaisesMessage(ValueError, "flags must be booleans"):
            ExecutionProfilePolicy("custom_report", attachments="yes")
        with self.assertRaisesMessage(ValueError, "Unknown subscription capability"):
            SubscriptionPolicy(capability="unknown")
        with self.assertRaisesMessage(ValueError, "Unknown subscription profile"):
            SubscriptionPolicy(profile="unknown")
        with self.assertRaisesMessage(ValueError, "Unknown subscription model mode"):
            SubscriptionPolicy(model_mode="unknown")

    def test_registry_rejects_duplicates_and_cross_descriptor_conflicts(self):
        with self.assertRaisesMessage(ValueError, "already registered"):
            register_runtime(RuntimeDescriptor(runtime_id=DEEP_AGENTS, name="Duplicate"))
        with self.assertRaisesMessage(ValueError, "Only one runtime can be the default"):
            register_runtime(RuntimeDescriptor(runtime_id="other-default", name="Other", default=True))
        with self.assertRaisesMessage(ValueError, "connection UUIDs must be unique"):
            register_runtime(
                RuntimeDescriptor(
                    runtime_id="other-connection",
                    name="Other",
                    connection_uuid=DEFAULT_CONNECTION,
                )
            )
        with self.assertRaisesMessage(ValueError, "Only one runtime can declare a subscription"):
            register_runtime(
                RuntimeDescriptor(
                    runtime_id="other-subscription",
                    name="Other",
                    model_modes=(PLATFORM_MANAGED, INSTANCE_MANAGED),
                    subscription=SubscriptionPolicy(),
                )
            )
        with self.assertRaisesMessage(ValueError, "Automation report kinds must be unique"):
            register_runtime(
                RuntimeDescriptor(
                    runtime_id="other-report",
                    name="Other",
                    execution_profiles=(ExecutionProfilePolicy("other_report"),),
                    automation_report_kind="testplanit",
                )
            )
        self.assertNotIn(
            "other-connection",
            registered_runtimes(),
        )
        with self.assertRaises(KeyError):
            unregister_runtime("missing-runtime")

    def test_register_and_unregister_round_trip(self):
        descriptor = RuntimeDescriptor(runtime_id="catalog-test", name="Catalog Test")
        self.addCleanup(self._remove_runtime, descriptor.runtime_id)
        self.assertIs(register_runtime(descriptor), descriptor)
        self.assertIs(get_runtime_descriptor("catalog-test"), descriptor)
        self.assertIn("catalog-test", registered_runtimes())
        self.assertIn(
            {
                "runtime_id": "catalog-test",
                "name": "Catalog Test",
                "label": "Catalog Test",
                "label_key": "catalog-test",
                "icon": "blocks",
                "description": "",
                "description_key": "",
                "model_modes": [PLATFORM_MANAGED],
            },
            runtime_catalog(),
        )
        self.assertIs(unregister_runtime("catalog-test"), descriptor)
        self.assertNotIn("catalog-test", registered_runtimes())

    def _remove_runtime(self, runtime_id):
        if runtime_id in registered_runtimes():
            unregister_runtime(runtime_id)


class RuntimeCatalogPolicyTests(SimpleTestCase):
    def _register(self, descriptor):
        self.addCleanup(self._remove_runtime, descriptor.runtime_id)
        return register_runtime(descriptor)

    def _remove_runtime(self, runtime_id):
        if runtime_id in registered_runtimes():
            unregister_runtime(runtime_id)

    def test_connection_runtime_declares_its_own_profile(self):
        policy = ExecutionProfilePolicy(
            "custom_report",
            requires_capability="knowledge_qa",
            attachments=False,
        )
        descriptor = self._register(
            RuntimeDescriptor(
                runtime_id="custom-report",
                name="Custom Report",
                execution_profiles=(policy,),
                automation_report_kind="custom-report",
            )
        )
        self.assertIn(
            ("custom-report", policy),
            [(item.runtime_id, declared) for item, declared in profile_policies("custom_report")],
        )
        self.assertEqual(resolve_execution_profile("custom-report", "custom_report"), (descriptor, policy))
        self.assertEqual(resolve_execution_profile("deep-agents", "custom_report"), None)
        self.assertEqual(resolve_execution_profile("deep-agents", "unknown_report"), None)
        self.assertEqual(runtime_automation_report_kind("custom-report"), "custom-report")
        self.assertEqual(execution_profile_for_runtime("custom-report"), "custom_report")
        self.assertEqual(
            execution_profile_for_snapshot({"agent_runtime": {"runtime_id": "custom-report"}}),
            "custom_report",
        )
        self.assertTrue(allows_query_rewrite("custom-report"))
        self.assertTrue(allows_query_rewrite("deep-agents", {"custom-report_automation_v1": True}))

    def test_internal_override_applies_only_without_connection_profile_declarations(self):
        override = ExecutionProfilePolicy(
            "internal_report",
            requires_capability="general_chat",
            attachments=False,
            overrides_connection=True,
        )
        descriptor = self._register(
            RuntimeDescriptor(
                runtime_id="internal-report",
                name="Internal Report",
                selectable=False,
                execution_profiles=(override,),
                automation_report_kind="internal-report",
                query_rewrite=False,
            )
        )
        self.assertEqual(resolve_execution_profile(DEEP_AGENTS, "internal_report"), (descriptor, override))
        self.assertEqual(resolve_execution_profile("unknown-runtime", "internal_report"), (descriptor, override))
        self.assertIsNone(resolve_execution_profile(CODEX, "internal_report"))
        self.assertFalse(allows_query_rewrite("internal-report"))
        self.assertTrue(allows_query_rewrite("deep-agents"))
        self.assertFalse(allows_query_rewrite("deep-agents", {"internal-report_automation_v1": True}))
