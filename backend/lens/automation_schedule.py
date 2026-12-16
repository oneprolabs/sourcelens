"""Recurrence evaluation in the task's local wall clock."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo


def next_occurrence(schedule, after):
    """Return the first UTC slot strictly after an aware instant.

    A window belongs to its starting day, includes both endpoints if aligned,
    and may end the next day. DST gaps have no slot; folds use the first instant.
    """

    zone = ZoneInfo(schedule["time_zone"])
    local_day = after.astimezone(zone).date()
    frequency = schedule["frequency"]
    hourly = schedule["mode"] == "hourly"
    start_time = time.fromisoformat(schedule["window_start" if hourly else "time"])
    end_time = time.fromisoformat(schedule["window_end"]) if hourly else start_time
    stride = timedelta(hours=schedule["interval_hours"] if hourly else 1)
    for offset in range(-1, 16):
        day = local_day + timedelta(days=offset)
        if frequency == "weekdays" and day.isoweekday() > 5:
            continue
        if frequency == "weekly" and day.isoweekday() != schedule["weekday"]:
            continue
        slot = datetime.combine(day, start_time)
        end = datetime.combine(day, end_time)
        if end < slot:
            end += timedelta(days=1)
        while slot <= end:
            instant = slot.replace(tzinfo=zone, fold=0).astimezone(UTC)
            if instant > after and instant.astimezone(zone).replace(tzinfo=None) == slot:
                return instant
            slot += stride
    raise ValueError("No valid occurrence in the upcoming schedule.")
