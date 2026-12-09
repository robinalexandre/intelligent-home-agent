"""The planned workout sessions (workout_schedule.py): when Aujourd'hui offers the next session."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from lineup_agent.workout_schedule import (
    MAX_SLOTS,
    ScheduleError,
    Slot,
    check_slots,
    stored_slots,
    window,
)

PARIS = ZoneInfo("Europe/Paris")
TUESDAY_14 = [Slot(2, "14:00")]


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def test_nothing_planned_has_no_window():
    assert window([], PARIS, at("2026-12-08T13:00:00+01:00"), []) is None


def test_on_a_planned_day_the_window_opens_two_hours_before_and_ends_at_midnight():
    # Tuesday 8 December 2026, 11:59 then 12:00 in Paris.
    shown = window(TUESDAY_14, PARIS, at("2026-12-08T11:59:00+01:00"), [])
    assert shown == {
        "day": "2026-12-08",
        "weekday": 2,
        "time": "14:00",
        "from": "2026-12-08T11:00:00Z",
        "until": "2026-12-08T23:00:00Z",
    }
    assert window(TUESDAY_14, PARIS, at("2026-12-08T23:30:00+01:00"), [])["day"] == "2026-12-08"


def test_after_the_planned_day_the_next_week_comes():
    shown = window(TUESDAY_14, PARIS, at("2026-12-09T00:00:00+01:00"), [])
    assert shown["day"] == "2026-12-15"
    assert shown["from"] == "2026-12-15T11:00:00Z"


def test_a_session_logged_that_day_closes_the_window():
    logs = [{"day": "2026-12-08", "time": "13:10"}]
    shown = window(TUESDAY_14, PARIS, at("2026-12-08T13:45:00+01:00"), logs)
    assert shown["day"] == "2026-12-15"


def test_a_morning_session_leaves_the_evening_one():
    slots = [Slot(2, "07:30"), Slot(2, "18:00")]
    logs = [{"day": "2026-12-08", "time": "07:45"}]
    shown = window(slots, PARIS, at("2026-12-08T09:00:00+01:00"), logs)
    assert (shown["day"], shown["time"], shown["from"]) == (
        "2026-12-08",
        "18:00",
        "2026-12-08T15:00:00Z",
    )


def test_a_session_on_another_day_does_not_count():
    logs = [{"day": "2026-12-07", "time": "14:00"}]
    shown = window(TUESDAY_14, PARIS, at("2026-12-08T12:30:00+01:00"), logs)
    assert shown["day"] == "2026-12-08"


def test_the_window_follows_the_zone_through_summer_time():
    # Sunday 28 March 2027: Paris moves from +01:00 to +02:00 at 02:00.
    sunday = [Slot(7, "07:30")]
    shown = window(sunday, PARIS, at("2027-03-27T12:00:00+01:00"), [])
    assert shown["from"] == "2027-03-28T03:30:00Z"
    assert shown["until"] == "2027-03-28T22:00:00Z"
    # And back on Sunday 31 October 2027.
    shown = window(sunday, PARIS, at("2027-10-30T12:00:00+02:00"), [])
    assert shown["from"] == "2027-10-31T04:30:00Z"
    assert shown["until"] == "2027-10-31T23:00:00Z"


def test_the_window_is_in_the_schedules_zone():
    shown = window(TUESDAY_14, ZoneInfo("America/New_York"), at("2026-12-08T12:00:00-05:00"), [])
    assert shown["from"] == "2026-12-08T17:00:00Z"
    assert shown["until"] == "2026-12-09T05:00:00Z"


def test_a_slot_just_after_midnight_opens_the_evening_before():
    shown = window([Slot(3, "00:30")], PARIS, at("2026-12-08T23:00:00+01:00"), [])
    assert shown["day"] == "2026-12-09"
    assert shown["from"] == "2026-12-08T21:30:00Z"


def test_slots_are_checked_deduplicated_and_sorted():
    slots = check_slots(
        [
            {"weekday": 5, "time": "07:30"},
            {"weekday": 2, "time": "14:00"},
            {"weekday": 5, "time": "07:30"},
        ]
    )
    assert slots == [Slot(2, "14:00"), Slot(5, "07:30")]


@pytest.mark.parametrize(
    ("sent", "field"),
    [
        ("tuesday", "slots"),
        (["x"], "slots[0]"),
        ([{"weekday": 0, "time": "14:00"}], "slots[0].weekday"),
        ([{"weekday": True, "time": "14:00"}], "slots[0].weekday"),
        ([{"weekday": 8, "time": "14:00"}], "slots[0].weekday"),
        ([{"weekday": 2, "time": "24:00"}], "slots[0].time"),
        ([{"weekday": 2, "time": "9:00"}], "slots[0].time"),
        (
            [{"weekday": d % 7 + 1, "time": f"{h:02d}:00"} for d in range(3) for h in range(6)],
            "slots",
        ),
    ],
)
def test_a_wrong_slot_names_its_field(sent, field):
    with pytest.raises(ScheduleError) as caught:
        check_slots(sent)
    assert caught.value.field == field
    assert MAX_SLOTS == 14


def test_a_stored_slot_that_cannot_be_read_is_skipped():
    kept = {"slots": [{"weekday": 2, "time": "14:00"}, {"weekday": 9}, "x"]}
    assert stored_slots(kept) == [Slot(2, "14:00")]
