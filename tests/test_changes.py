"""Tests for profile changes worked out on the schedule as just read."""

from __future__ import annotations

import pytest

from custom_components.bosch_shc_schedule.changes import (
    ScheduleChangedError,
    SkipReason,
    profiles_from_ws_unchecked,
    replace_days,
    replace_profiles,
    restore_plan,
    same_profiles,
    switch_points_from_service,
)
from custom_components.bosch_shc_schedule.models import (
    DAYS,
    RoomSchedules,
    ScheduleValidationError,
    SwitchPoint,
    profiles_to_ws,
)
from tests.common import load_fixture

SYS = "11111111-2222-4333-8444-555555555555"
UNNAMED = "abcd0001-0000-4000-8000-00000000beef"
VACATION = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"
WORK = "0b1d2e3f-4a5b-4c6d-8e7f-901a2b3c4d5e"

NIGHT = SwitchPoint(0, 17.0)
MORNING = SwitchPoint(390, 21.0)


def _room() -> RoomSchedules:
    return RoomSchedules.from_api("hz_1", load_fixture("schedules_hz_1.json"))


def _unnamed():
    return _room().get(UNNAMED)


def _edited(schedule, day: str = "MONDAY", temperature: float = 22.5):
    profiles = dict(schedule.profiles)
    profiles[day] = (SwitchPoint(0, temperature),)
    return profiles


def test_replace_profiles_returns_the_new_profiles() -> None:
    schedule = _unnamed()
    new = _edited(schedule)

    assert replace_profiles(new)(schedule) == new


def test_replace_profiles_with_matching_expected_state() -> None:
    schedule = _unnamed()
    new = _edited(schedule)

    assert replace_profiles(new, expected=dict(schedule.profiles))(schedule) == new


def test_replace_profiles_refuses_if_changed_meanwhile() -> None:
    schedule = _unnamed()
    loaded_by_editor = _edited(schedule, "TUESDAY", 19.0)

    with pytest.raises(ScheduleChangedError, match=UNNAMED):
        replace_profiles(_edited(schedule), expected=loaded_by_editor)(schedule)


def test_replace_days_keeps_the_other_days() -> None:
    schedule = _unnamed()

    profiles = replace_days(["MONDAY", "FRIDAY"], [MORNING, NIGHT])(schedule)

    assert profiles["MONDAY"] == profiles["FRIDAY"] == (NIGHT, MORNING)
    for day in set(DAYS) - {"MONDAY", "FRIDAY"}:
        assert profiles[day] == schedule.profiles[day]


@pytest.mark.parametrize(
    ("days", "points", "message"),
    [
        (["FUNDAY"], [NIGHT], "Unknown day"),
        ([], [NIGHT], "At least one day"),
        (["MONDAY"], [], "At least one switch point"),
    ],
    ids=["unknown-day", "no-day", "no-point"],
)
def test_replace_days_refuses_bad_input(days, points, message) -> None:
    with pytest.raises(ScheduleValidationError, match=message):
        replace_days(days, points)


def test_same_profiles_ignores_list_or_tuple() -> None:
    schedule = _unnamed()
    as_lists = {day: list(points) for day, points in schedule.profiles.items()}

    assert same_profiles(schedule.profiles, as_lists)


def test_same_profiles_sees_a_missing_day() -> None:
    schedule = _unnamed()
    without_sunday = {k: v for k, v in schedule.profiles.items() if k != "SUNDAY"}

    assert not same_profiles(schedule.profiles, without_sunday)


def test_unchecked_ws_profiles_round_trip() -> None:
    schedule = _unnamed()

    parsed = profiles_from_ws_unchecked(profiles_to_ws(schedule.profiles))

    assert same_profiles(parsed, schedule.profiles)


def test_unchecked_ws_profiles_accept_what_writing_would_refuse() -> None:
    parsed = profiles_from_ws_unchecked(
        {"MONDAY": [{"time": "06:10", "temperature": 40}]}
    )

    assert parsed == {"MONDAY": (SwitchPoint(370, 40.0),)}


@pytest.mark.parametrize(
    "data",
    [[], {"MONDAY": "none"}, {"MONDAY": [{"time": "6 Uhr", "temperature": 20}]}],
    ids=["not-object", "not-list", "bad-time"],
)
def test_unchecked_ws_profiles_refuse_a_wrong_shape(data) -> None:
    with pytest.raises(ScheduleValidationError):
        profiles_from_ws_unchecked(data)


@pytest.mark.parametrize(
    ("time", "minutes"),
    [("06:30", 390), ("06:30:00", 390), ("00:00:00", 0)],
    ids=["hh-mm", "time-selector", "midnight"],
)
def test_switch_points_from_service_accept_selector_times(time, minutes) -> None:
    points = switch_points_from_service([{"time": time, "temperature": 21.0}])

    assert points == [SwitchPoint(minutes, 21.0)]


def test_switch_points_from_service_refuse_seconds() -> None:
    with pytest.raises(ScheduleValidationError):
        switch_points_from_service([{"time": "06:30:15", "temperature": 21.0}])


def _with_monday_temperature(schedule_ids: set[str], temperature: float) -> dict:
    data = load_fixture("schedules_hz_1.json")
    for schedule in data["scheduleData"]:
        if schedule["id"] in schedule_ids:
            point = schedule["profiles"][0]["switchPoints"][0]
            point["value"]["temperature"] = temperature
    return data


def _skipped(plan) -> dict[str, SkipReason]:
    return {skipped.schedule_id: skipped.reason for skipped in plan.skipped}


def test_restore_plan_writes_only_changed_schedules() -> None:
    backed_up = _room()
    current = RoomSchedules.from_api("hz_1", _with_monday_temperature({UNNAMED}, 18.5))

    plan = restore_plan(current, backed_up)

    assert [step.schedule.id for step in plan.steps] == [UNNAMED]
    assert plan.steps[0].schedule == current.get(UNNAMED)
    assert plan.steps[0].profiles == backed_up.get(UNNAMED).profiles
    assert _skipped(plan) == {
        VACATION: SkipReason.UNCHANGED,
        SYS: SkipReason.UNCHANGED,
        WORK: SkipReason.UNCHANGED,
    }


def test_restore_plan_writes_nothing_if_unchanged() -> None:
    assert restore_plan(_room(), _room()).steps == ()


def test_restore_plan_skips_deleted_and_system_schedules() -> None:
    backed_up_data = load_fixture("schedules_hz_1.json")
    for schedule in backed_up_data["scheduleData"]:
        for profile in schedule["profiles"]:
            profile["switchPoints"][0]["value"]["temperature"] = 6.0
    current_data = load_fixture("schedules_hz_1.json")
    current_data["scheduleData"] = [
        s for s in current_data["scheduleData"] if s["id"] != VACATION
    ]

    plan = restore_plan(
        RoomSchedules.from_api("hz_1", current_data),
        RoomSchedules.from_api("hz_1", backed_up_data),
    )

    assert sorted(step.schedule.id for step in plan.steps) == sorted([WORK, UNNAMED])
    assert _skipped(plan) == {
        VACATION: SkipReason.DELETED,
        SYS: SkipReason.READ_ONLY,
    }


def test_restore_plan_skips_an_invalid_schedule_and_restores_the_others() -> None:
    """A schedule the controller held off the rules must not block the rest."""
    backed_up_data = _with_monday_temperature({VACATION}, 18.5)
    unnamed = next(s for s in backed_up_data["scheduleData"] if s["id"] == UNNAMED)
    unnamed["profiles"][0]["switchPoints"][0]["startTimeMinutes"] = 7

    plan = restore_plan(_room(), RoomSchedules.from_api("hz_1", backed_up_data))

    assert [step.schedule.id for step in plan.steps] == [VACATION]
    assert _skipped(plan)[UNNAMED] is SkipReason.INVALID
    invalid = next(s for s in plan.skipped if s.schedule_id == UNNAMED)
    assert "MONDAY" in (invalid.detail or "")


def test_restore_plan_takes_switch_points_on_the_five_minute_raster() -> None:
    backed_up = RoomSchedules.from_api(
        "hz_1", load_fixture("schedules_five_minute_raster.json")
    )
    current_data = load_fixture("schedules_five_minute_raster.json")
    for profile in current_data["scheduleData"][0]["profiles"]:
        profile["switchPoints"] = profile["switchPoints"][:1]
    current = RoomSchedules.from_api("hz_1", current_data)

    plan = restore_plan(current, backed_up)

    assert [step.profiles for step in plan.steps] == [backed_up.schedules[0].profiles]
    assert plan.skipped == ()
