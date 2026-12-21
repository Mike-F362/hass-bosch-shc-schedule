"""Tests for the schedule data model (made-up fixtures, real structure)."""

from __future__ import annotations

import copy
from datetime import UTC, datetime
import math

import pytest

from custom_components.bosch_shc_schedule.models import (
    DAYS,
    MAX_TEMPERATURE,
    MIN_TEMPERATURE,
    MINUTES_PER_DAY,
    TIME_STEP_MINUTES,
    ClimateState,
    Room,
    RoomSchedules,
    Schedule,
    ScheduleDataError,
    ScheduleReadOnlyError,
    ScheduleValidationError,
    SwitchPoint,
    TemperatureLevel,
    minutes_to_time,
    profiles_from_ws,
    profiles_to_ws,
    schedule_labels,
    time_to_minutes,
    validate_profiles,
)
from tests.common import load_fixture

WORK = "0b1d2e3f-4a5b-4c6d-8e7f-901a2b3c4d5e"
SYS = "11111111-2222-4333-8444-555555555555"
UNNAMED = "abcd0001-0000-4000-8000-00000000beef"
VACATION = "5e6f7a8b-9c0d-4e1f-a2b3-c4d5e6f7a8b9"


def _room(data=None) -> RoomSchedules:
    return RoomSchedules.from_api("hz_1", data or load_fixture("schedules_hz_1.json"))


def _week(*points: tuple[int, float]) -> dict[str, tuple[SwitchPoint, ...]]:
    day = tuple(SwitchPoint(m, t) for m, t in points)
    return dict.fromkeys(DAYS, day)


def _ws_week(points: list[dict]) -> dict[str, list[dict]]:
    return {day: copy.deepcopy(points) for day in DAYS}


# --- time helpers ---------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes", "text"), [(0, "00:00"), (75, "01:15"), (1425, "23:45")]
)
def test_time_round_trip(minutes, text):
    assert minutes_to_time(minutes) == text
    assert time_to_minutes(text) == minutes


@pytest.mark.parametrize(
    "text",
    [
        "24:00",
        "12:60",
        "1:00",
        "12:00:00",
        "",
        None,
        60,
        "\u0661\u0662:\u0663\u0660",  # Arabic-Indic digits for 12:30
        "\uff11\uff12:\uff10\uff10",  # full-width digits for 12:00
    ],
    ids=[
        "hour-24",
        "minute-60",
        "single-digit-hour",
        "with-seconds",
        "empty",
        "none",
        "int",
        "arabic-indic-digits",
        "full-width-digits",
    ],
)
def test_time_to_minutes_rejects(text):
    with pytest.raises(ScheduleValidationError):
        time_to_minutes(text)


@pytest.mark.parametrize("minutes", [-1, 1440])
def test_minutes_to_time_rejects(minutes):
    with pytest.raises(ScheduleValidationError):
        minutes_to_time(minutes)


def test_every_raster_time_round_trips_and_validates():
    """Exhaustive over the day: all 288 raster times are accepted."""
    for minutes in range(0, MINUTES_PER_DAY, TIME_STEP_MINUTES):
        assert time_to_minutes(minutes_to_time(minutes)) == minutes
    points = tuple(
        SwitchPoint(minutes, 20.0)
        for minutes in range(0, MINUTES_PER_DAY, TIME_STEP_MINUTES)
    )
    validate_profiles(dict.fromkeys(DAYS, points))


def test_raster_is_five_minutes():
    """The Bosch app stores switch points like 06:05; finer was never seen."""
    assert TIME_STEP_MINUTES == 5


def test_plan_on_the_five_minute_raster_is_written_back_unchanged():
    raw = load_fixture("schedules_five_minute_raster.json")["scheduleData"][0]
    schedule = Schedule.from_api(raw)
    assert [point.time for point in schedule.profiles["MONDAY"]] == [
        "00:00",
        "06:05",
        "11:50",
        "21:35",
    ]
    validate_profiles(schedule.profiles)
    assert schedule.to_api_payload() == raw


def test_changing_one_day_keeps_the_five_minute_points_of_the_others():
    raw = load_fixture("schedules_five_minute_raster.json")["scheduleData"][0]
    schedule = Schedule.from_api(raw)
    profiles = {**schedule.profiles, "SUNDAY": (SwitchPoint(0, 19.0),)}
    payload = schedule.to_api_payload(profiles)
    assert payload["profiles"][:6] == raw["profiles"][:6]
    assert payload["profiles"][6]["switchPoints"][0]["value"]["temperature"] == 19.0


@pytest.mark.parametrize("minutes", [367, 361, 364], ids=["06:07", "06:01", "06:04"])
def test_time_between_the_five_minute_steps_is_invalid(minutes):
    with pytest.raises(ScheduleValidationError, match="on the 5-minute raster"):
        validate_profiles(_week((0, 20.0), (minutes, 21.0)))


@pytest.mark.parametrize(
    "temperature", [MIN_TEMPERATURE + 0.5 * step for step in range(51)]
)
def test_every_temperature_step_is_valid(temperature):
    validate_profiles(_week((0, temperature)))


@pytest.mark.parametrize(
    "temperature",
    [MIN_TEMPERATURE - 0.5, MAX_TEMPERATURE + 0.5, 20.1, math.nan, math.inf],
    ids=["below-min", "above-max", "off-step", "nan", "inf"],
)
def test_temperature_outside_range_or_step_is_invalid(temperature):
    with pytest.raises(ScheduleValidationError):
        validate_profiles(_week((0, temperature)))


# --- parsing ----------------------------------------------------------------


def test_parse_room_schedules():
    room = _room()
    assert room.room_id == "hz_1"
    assert room.active_schedule_id == WORK
    assert room.has_free_slots is True
    assert [s.id for s in room.schedules] == [VACATION, SYS, WORK, UNNAMED]
    assert room.active_schedule is room.get(WORK)
    work = room.get(WORK)
    assert work.name == "Workday  "
    assert work.display_name == "Workday"
    assert work.schedule_type == "CUSTOM"
    assert list(work.profiles) == list(DAYS)
    assert work.profiles["MONDAY"][1] == SwitchPoint(330, 21.5)
    assert work.profiles["MONDAY"][1].time == "05:30"
    assert room.get(SYS).is_system
    assert room.get(SYS).is_read_only
    assert not work.is_read_only
    assert room.get(UNNAMED).name is None
    assert room.get(UNNAMED).display_name is None


def test_schedules_remember_their_room():
    room = _room()
    assert {s.room_id for s in room.schedules} == {"hz_1"}
    assert room.get(WORK).with_profiles(_week((0, 19.5))).room_id == "hz_1"


def test_room_does_not_affect_schedule_equality():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    assert Schedule.from_api(raw, room_id="hz_1") == Schedule.from_api(raw)


def test_parse_empty_room():
    room = RoomSchedules.from_api("hz_3", load_fixture("schedules_hz_3.json"))
    assert room.schedules == ()
    assert room.active_schedule_id is None
    assert room.active_schedule is None
    assert room.labels == {}


def test_active_schedule_unknown_id():
    data = load_fixture("schedules_hz_1.json")
    data["activeScheduleId"] = "ffffffff-ffff-4fff-8fff-ffffffffffff"
    assert _room(data).active_schedule is None


def test_get_unknown_schedule():
    assert _room().get("nope") is None


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(scheduleData="x"),
        lambda d: d["scheduleData"][0].pop("id"),
        lambda d: d["scheduleData"][0].update(profiles=None),
        lambda d: d["scheduleData"][0]["profiles"][0].pop("day"),
        lambda d: d["scheduleData"][0]["profiles"][0].update(switchPoints={}),
        lambda d: d["scheduleData"][0]["profiles"][0]["switchPoints"][0].pop("value"),
        lambda d: d["scheduleData"][0]["profiles"][0]["switchPoints"][0].update(
            startTimeMinutes="0"
        ),
        lambda d: d["scheduleData"].append("not an object"),
        lambda d: d["scheduleData"][0]["profiles"][0]["switchPoints"][0].update(
            startTimeMinutes=1440
        ),
        lambda d: d["scheduleData"][0]["profiles"][0]["switchPoints"][0].update(
            startTimeMinutes=-5
        ),
    ],
    ids=[
        "schedule-data-not-a-list",
        "schedule-without-id",
        "profiles-not-a-list",
        "profile-without-day",
        "switch-points-not-a-list",
        "switch-point-without-value",
        "start-minutes-as-string",
        "schedule-not-an-object",
        "start-minutes-past-the-day",
        "start-minutes-before-the-day",
    ],
)
def test_parse_rejects_malformed(mutate):
    data = load_fixture("schedules_hz_1.json")
    mutate(data)
    with pytest.raises(ScheduleDataError):
        _room(data)


def test_parse_rejects_non_object():
    with pytest.raises(ScheduleDataError):
        RoomSchedules.from_api("hz_1", [])


def test_parse_rooms():
    rooms = [Room.from_api(item) for item in load_fixture("rooms.json")]
    assert rooms[0] == Room("hz_1", "Living Room", "icon_room_living_room")
    assert [r.id for r in rooms] == ["hz_1", "hz_2", "hz_3"]


def test_room_without_name_is_named_by_id():
    assert Room.from_api({"id": "hz_9", "name": "  "}).name == "hz_9"


def test_room_without_id_is_rejected():
    with pytest.raises(ScheduleDataError):
        Room.from_api({"name": "x"})


def test_parse_climate_state():
    state = ClimateState.from_api(load_fixture("climate_hz_1.json"))
    assert state.operation_mode == "AUTOMATIC"
    assert state.setpoint_temperature == 21.5
    assert state.active_schedule_id == WORK
    assert state.next_change is not None
    assert state.next_change.time == datetime(2026, 12, 8, 6, 30, tzinfo=UTC)
    assert state.next_change.temperature == 18.0
    assert state.next_change.to_ws() == {
        "time": "2026-12-08T06:30:00+00:00",
        "temperature": 18.0,
    }


def test_parse_climate_state_from_bare_state():
    data = load_fixture("climate_hz_1.json")["state"]
    assert ClimateState.from_api(data).setpoint_temperature == 21.5


def test_climate_state_without_next_change():
    """Seen while a window was open (ventilation mode)."""
    state = ClimateState.from_api(load_fixture("climate_ventilation.json"))
    assert state.next_change is None
    assert state.setpoint_temperature == 8.0


def test_climate_state_next_change_falls_back_to_top_level_time():
    state = {"nextSetPointTemperatureChange": "2026-12-08T06:30:00Z"}
    change = ClimateState.from_api(state).next_change
    assert change.time == datetime(2026, 12, 8, 6, 30, tzinfo=UTC)
    assert change.temperature is None


@pytest.mark.parametrize(
    "when",
    ["tomorrow", "2026-12-08T06:30:00", 1765175400],
    ids=["text", "naive", "int"],
)
def test_climate_state_unusable_next_change_time_is_ignored(when):
    state = {"nextChange": {"nextSetPointTemperatureChange": when}}
    assert ClimateState.from_api(state).next_change is None


@pytest.mark.parametrize(
    "data", ["x", {"state": "x"}], ids=["not-an-object", "state-not-an-object"]
)
def test_climate_state_rejects_malformed(data):
    with pytest.raises(ScheduleDataError):
        ClimateState.from_api(data)


def test_parse_temperature_level():
    level = TemperatureLevel.from_api(load_fixture("temperature_hz_1.json"))
    assert level.temperature == 20.7


def test_parse_temperature_level_from_bare_state():
    data = load_fixture("temperature_hz_1.json")["state"]
    assert TemperatureLevel.from_api(data).temperature == 20.7


@pytest.mark.parametrize(
    "state", [{}, {"temperature": None}, {"temperature": "warm"}, {"temperature": True}]
)
def test_temperature_level_without_number_is_unknown(state):
    assert TemperatureLevel.from_api({"state": state}).temperature is None


@pytest.mark.parametrize(
    "data", ["x", {"state": "x"}], ids=["not-an-object", "state-not-an-object"]
)
def test_temperature_level_rejects_malformed(data):
    with pytest.raises(ScheduleDataError):
        TemperatureLevel.from_api(data)


# --- write payload --------------------------------------------------------


@pytest.mark.parametrize(
    "schedule_id", [VACATION, WORK, UNNAMED], ids=["named-icon", "padded", "unnamed"]
)
def test_unchanged_payload_equals_original(schedule_id):
    """Writing a schedule back unchanged must send exactly what was read."""
    raw = next(
        item
        for item in load_fixture("schedules_hz_1.json")["scheduleData"]
        if item["id"] == schedule_id
    )
    assert Schedule.from_api(raw).to_api_payload() == raw


def test_payload_preserves_unknown_fields():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    raw["futureField"] = {"nested": [1, 2]}
    raw["attributeExtensionMap"]["Unknown"] = "kept"
    raw["profiles"][0]["futureDayField"] = True
    schedule = Schedule.from_api(raw)
    payload = schedule.to_api_payload(_week((0, 17.0), (360, 20.0)))
    assert payload["futureField"] == {"nested": [1, 2]}
    assert payload["attributeExtensionMap"] == {
        "ScheduleType": "CUSTOM",
        "ClimateRoomControlMode": "HEATING",
        "Unknown": "kept",
    }
    assert payload["name"] == "Workday  "
    assert payload["@type"] == "scheduleData"
    assert payload["id"] == WORK
    assert payload["profiles"][0]["futureDayField"] is True
    assert [p["day"] for p in payload["profiles"]] == list(DAYS)
    assert payload["profiles"][3]["switchPoints"] == [
        {
            "startTimeMinutes": 0,
            "value": {"@type": "temperatureSwitchPointValue", "temperature": 17.0},
        },
        {
            "startTimeMinutes": 360,
            "value": {"@type": "temperatureSwitchPointValue", "temperature": 20.0},
        },
    ]


def test_payload_does_not_mutate_schedule():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    schedule = Schedule.from_api(raw)
    payload = schedule.to_api_payload(_week((0, 17.0)))
    payload["attributeExtensionMap"]["ScheduleType"] = "changed"
    assert schedule.raw == raw
    assert schedule.profiles["MONDAY"][0] == SwitchPoint(0, 16.0)


def test_payload_without_name_and_icon_stays_without():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][3]
    payload = Schedule.from_api(raw).to_api_payload(_week((0, 19.0)))
    assert "name" not in payload
    assert "iconId" not in payload


def test_payload_refuses_system_schedule():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][1]
    with pytest.raises(ScheduleReadOnlyError):
        Schedule.from_api(raw).to_api_payload()


def test_payload_validates_profiles():
    raw = load_fixture("schedules_hz_1.json")["scheduleData"][2]
    with pytest.raises(ScheduleValidationError):
        Schedule.from_api(raw).to_api_payload(_week((0, 17.2)))


def test_with_profiles():
    schedule = _room().get(WORK)
    changed = schedule.with_profiles(_week((0, 19.5)))
    assert changed.profiles["SUNDAY"] == (SwitchPoint(0, 19.5),)
    assert changed.raw is schedule.raw
    assert changed.id == schedule.id
    with pytest.raises(ScheduleValidationError):
        schedule.with_profiles(_week((15, 19.5)))


# --- validation -------------------------------------------------------------


def test_valid_profiles_pass():
    validate_profiles(_week((0, 5.0), (5, 30.0), (1435, 17.5)))


@pytest.mark.parametrize(
    ("profiles", "message"),
    [
        ({d: (SwitchPoint(0, 20.0),) for d in DAYS[:-1]}, "Missing day"),
        (
            {**_week((0, 20.0)), "HOLIDAY": (SwitchPoint(0, 20.0),)},
            "Unknown day",
        ),
        ({**_week((0, 20.0)), "MONDAY": ()}, "at least one"),
        (_week((60, 20.0)), "must be 00:00"),
        (_week((0, 20.0), (360, 21.0), (360, 22.0)), "strictly ascending"),
        (_week((0, 20.0), (720, 21.0), (360, 22.0)), "strictly ascending"),
        (_week((0, 20.0), (1440, 21.0)), "outside of the day"),
        (_week((0, 20.0), (367, 21.0)), "on the 5-minute raster"),
        (_week((0, 4.5)), "outside of"),
        (_week((0, 30.5)), "outside of"),
        (_week((0, 20.25)), "multiple of 0.5"),
        (_week((0, 20.0), (360, True)), "outside of"),
    ],
    ids=[
        "missing-day",
        "unknown-day",
        "empty-day",
        "first-not-midnight",
        "duplicate-time",
        "descending",
        "end-of-day",
        "off-raster",
        "too-cold",
        "too-warm",
        "off-step",
        "bool-temperature",
    ],
)
def test_validation_rules(profiles, message):
    with pytest.raises(ScheduleValidationError, match=message):
        validate_profiles(profiles)


def test_validation_names_the_day():
    profiles = {**_week((0, 20.0)), "THURSDAY": (SwitchPoint(0, 31.0),)}
    with pytest.raises(ScheduleValidationError, match="THURSDAY 00:00"):
        validate_profiles(profiles)


# --- websocket shape --------------------------------------------------------


def test_ws_round_trip():
    schedule = _room().get(WORK)
    ws = profiles_to_ws(schedule.profiles)
    assert list(ws) == list(DAYS)
    assert ws["MONDAY"][1] == {"time": "05:30", "temperature": 21.5}
    assert profiles_from_ws(ws) == dict(schedule.profiles)


def test_profiles_from_ws_accepts_int_temperature():
    profiles = profiles_from_ws(_ws_week([{"time": "00:00", "temperature": 20}]))
    assert profiles["MONDAY"] == (SwitchPoint(0, 20.0),)
    assert isinstance(profiles["MONDAY"][0].temperature, float)


@pytest.mark.parametrize(
    "data",
    [
        [],
        {**_ws_week([{"time": "00:00", "temperature": 20}]), "MONDAY": "x"},
        _ws_week(["00:00"]),
        _ws_week([{"time": "00:00"}]),
        _ws_week([{"time": "00:00", "temperature": "20"}]),
        _ws_week([{"time": "0:00", "temperature": 20}]),
        _ws_week(
            [{"time": "00:00", "temperature": 20}, {"time": "06:07", "temperature": 21}]
        ),
    ],
)
def test_profiles_from_ws_rejects(data):
    with pytest.raises(ScheduleValidationError):
        profiles_from_ws(data)


def test_schedule_to_ws():
    room = _room()
    labels = room.labels
    ws = room.get(WORK).to_ws(labels[WORK])
    assert ws["id"] == WORK
    assert ws["name"] == "Workday"
    assert ws["label"] == "Workday"
    assert ws["type"] == "CUSTOM"
    assert ws["read_only"] is False
    assert ws["profiles"]["SATURDAY"][0] == {"time": "00:00", "temperature": 16.0}
    system = room.get(SYS).to_ws()
    assert system["read_only"] is True
    assert "label" not in system
    assert room.get(UNNAMED).to_ws()["name"] is None


# --- labels -----------------------------------------------------------------


def test_labels_of_fixture_room():
    room = _room()
    assert room.labels == {
        VACATION: "Vacation",
        SYS: "System",
        WORK: "Workday",
        UNNAMED: "Plan abcd",
    }
    assert room.schedule_by_label("Plan abcd").id == UNNAMED
    assert room.schedule_by_label("Workday  ") is None


def _schedule(schedule_id: str, name: str | None, kind: str = "CUSTOM") -> Schedule:
    raw = {
        "@type": "scheduleData",
        "id": schedule_id,
        "profiles": [],
        "attributeExtensionMap": {"ScheduleType": kind},
    }
    if name is not None:
        raw["name"] = name
    return Schedule.from_api(raw)


def test_labels_duplicates_get_counters():
    schedules = [
        _schedule("a1", "Vacation"),
        _schedule("a2", "Vacation "),
        _schedule("a3", " Vacation"),
        _schedule("a4", "Vacation (2)"),
        _schedule("a5", "   "),
        _schedule("a6", None),
        _schedule("a7", "Named system", "SYSTEM"),
    ]
    assert schedule_labels(schedules) == {
        "a1": "Vacation",
        "a2": "Vacation (2)",
        "a3": "Vacation (3)",
        "a4": "Vacation (2) (2)",
        "a5": "Plan a5",
        "a6": "Plan a6",
        "a7": "System",
    }


def test_labels_of_same_names_follow_the_schedule_ids_not_the_order():
    """The controller's order is not stable; "(2)" must keep naming one plan."""
    schedules = [
        _schedule("c3", "Holiday"),
        _schedule("a1", "Holiday"),
        _schedule("b2", "Holiday"),
    ]

    labels = schedule_labels(schedules)

    assert labels == {"a1": "Holiday", "b2": "Holiday (2)", "c3": "Holiday (3)"}
    assert schedule_labels(reversed(schedules)) == labels


def test_labels_two_unnamed_with_same_prefix():
    schedules = [_schedule("abcd-1", None), _schedule("abcd-2", "")]
    assert schedule_labels(schedules) == {
        "abcd-1": "Plan abcd",
        "abcd-2": "Plan abcd (2)",
    }


def test_sorted_labels_named_then_unnamed_then_system():
    schedules = (
        _schedule("sys", None, "SYSTEM"),
        _schedule("bbbb", None),
        _schedule("n1", "work"),
        _schedule("aaaa", ""),
        _schedule("n2", "\u00c4pfel"),
        _schedule("n3", "Vacation"),
        _schedule("n4", "apple"),
    )
    room = RoomSchedules("hz_1", None, False, schedules)
    expected = [
        "\u00c4pfel",
        "apple",
        "Vacation",
        "work",
        "Plan aaaa",
        "Plan bbbb",
        "System",
    ]
    assert room.sorted_labels == expected
    reordered = RoomSchedules("hz_1", None, False, schedules[::-1])
    assert reordered.sorted_labels == expected
