from unittest.mock import patch

from django.test import SimpleTestCase

from core import _drop_transient_infra_events, _init_sentry


class SentryStartupTests(SimpleTestCase):
    def test_configured_error_monitoring_keeps_legacy_options(self):
        with patch.multiple(
            'core.settings.sentry',
            SENTRY_ENABLED=True,
            SENTRY_DSN='https://public@example.invalid/1',
            SENTRY_PROFILING_SAMPLE_RATE=0.25,
            SENTRY_SEND_DEFAULT_PII=False,
        ), patch('sentry_sdk.init') as init:
            _init_sentry()
        options = init.call_args.kwargs
        self.assertEqual(options['dsn'], 'https://public@example.invalid/1')
        self.assertEqual(options['profiles_sample_rate'], 0.25)
        self.assertIs(options['send_default_pii'], False)
        self.assertIs(options['before_send'], _drop_transient_infra_events)

    def test_initialization_errors_are_not_silenced(self):
        with patch.multiple(
            'core.settings.sentry', SENTRY_ENABLED=True, SENTRY_DSN='https://public@example.invalid/1'
        ), patch('sentry_sdk.init', side_effect=ValueError('invalid option')):
            with self.assertRaisesRegex(ValueError, 'invalid option'):
                _init_sentry()
