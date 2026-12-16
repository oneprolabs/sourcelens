"""Wall clock recurrence regression tests."""

from datetime import UTC, datetime

from django.test import SimpleTestCase
from lens.automation_schedule import next_occurrence


class AutomationScheduleTests(SimpleTestCase):
    def test_friday_window_starts_on_friday_and_finishes_on_saturday(self):
        schedule = dict(
            frequency="weekdays",
            mode="hourly",
            time_zone="Asia/Shanghai",
            window_start="22:30",
            window_end="02:30",
            interval_hours=2,
        )
        friday = datetime(2026, 12, 18, 14, 30, tzinfo=UTC)
        saturday = datetime(2026, 12, 18, 18, 30, tzinfo=UTC)
        monday = datetime(2026, 12, 21, 14, 30, tzinfo=UTC)
        self.assertEqual(next_occurrence(schedule, friday), datetime(2026, 12, 18, 16, 30, tzinfo=UTC))
        self.assertEqual(next_occurrence(schedule, saturday), monday)

    def test_missing_dst_minute_is_skipped_and_repeated_minute_runs_once(self):
        schedule = dict(frequency="daily", mode="fixed", time_zone="America/New_York", time="02:30")
        self.assertEqual(
            next_occurrence(schedule, datetime(2026, 3, 8, 0, tzinfo=UTC)),
            datetime(2026, 3, 9, 6, 30, tzinfo=UTC),
        )
        schedule["time"] = "01:30"
        first = datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
        self.assertEqual(next_occurrence(schedule, datetime(2026, 11, 1, 0, tzinfo=UTC)), first)
        self.assertEqual(next_occurrence(schedule, first), datetime(2026, 11, 2, 6, 30, tzinfo=UTC))

    def test_weekly_uses_iso_weekday_in_task_zone(self):
        schedule = dict(frequency="weekly", mode="fixed", time_zone="Asia/Shanghai", weekday=3, time="03:15")
        self.assertEqual(
            next_occurrence(schedule, datetime(2026, 12, 15, 0, tzinfo=UTC)),
            datetime(2026, 12, 15, 19, 15, tzinfo=UTC),
        )
