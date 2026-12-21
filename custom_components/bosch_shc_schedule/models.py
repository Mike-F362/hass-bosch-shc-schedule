"""Data model for heating schedules of the Bosch Smart Home Controller.

Pure Python, no Home Assistant imports. Three shapes meet here:

* the controller's JSON (``scheduleData`` objects with ``profiles`` and
  ``switchPoints``, minutes since midnight),
* the dataclasses below,
* the websocket shape shared with the Lovelace card
  (``profiles: {"MONDAY": [{"time": "HH:MM", "temperature": 21.5}], ...}``).

Data read from the controller is parsed leniently (only the structure and
that switch points lie within the day are checked); data that is about to be
written is validated strictly.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import copy
from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Any, Final, TypeGuard
import unicodedata

DAYS: Final = (
    "MONDAY",
    "TUESDAY",
    "WEDNESDAY",
    "THURSDAY",
    "FRIDAY",
    "SATURDAY",
    "SUNDAY",
)

MINUTES_PER_DAY: Final = 1440
# The controller holds switch points the Bosch app stored on a 5-minute raster
# (e.g. 06:05, seen 2026-12-21). Whether it accepts anything finer is unknown.
TIME_STEP_MINUTES: Final = 5
MIN_TEMPERATURE: Final = 5.0
MAX_TEMPERATURE: Final = 30.0
TEMPERATURE_STEP: Final = 0.5

SCHEDULE_TYPE_CUSTOM: Final = "CUSTOM"
SCHEDULE_TYPE_SYSTEM: Final = "SYSTEM"

SWITCH_POINT_VALUE_TYPE: Final = "temperatureSwitchPointValue"

SYSTEM_LABEL: Final = "System"
UNNAMED_LABEL_PREFIX: Final = "Plan"

# ASCII digits only: \d would also accept e.g. Arabic-Indic digits.
_TIME_PATTERN: Final = re.compile(r"([0-9]{2}):([0-9]{2})")

type Profiles = Mapping[str, tuple[SwitchPoint, ...]]


class ScheduleError(ValueError):
    """Base class for schedule data errors."""


class ScheduleValidationError(ScheduleError):
    """A schedule that is about to be written breaks a controller rule."""


class ScheduleReadOnlyError(ScheduleError):
    """The schedule must not be written (SYSTEM schedules are untested)."""


class ScheduleDataError(ScheduleError):
    """Data read from the controller does not have the expected structure."""


def minutes_to_time(minutes: int) -> str:
    """Format minutes since midnight as "HH:MM"."""
    if not 0 <= minutes < MINUTES_PER_DAY:
        raise ScheduleValidationError(
            f"Minutes {minutes} are outside of a day (0-{MINUTES_PER_DAY - 1})"
        )
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def time_to_minutes(value: str) -> int:
    """Parse "HH:MM" into minutes since midnight."""
    match = _TIME_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ScheduleValidationError(f"Time {value!r} is not in HH:MM format")
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        raise ScheduleValidationError(f"Time {value!r} is not a valid time of day")
    return hours * 60 + minutes


@dataclass(frozen=True, slots=True)
class SwitchPoint:
    """From ``minutes`` after midnight on, the room is heated to ``temperature``."""

    minutes: int
    temperature: float

    @property
    def time(self) -> str:
        """Start time as "HH:MM"."""
        return minutes_to_time(self.minutes)

    @classmethod
    def from_api(cls, data: Any) -> SwitchPoint:
        """Parse a controller ``switchPoints`` entry."""
        try:
            minutes = data["startTimeMinutes"]
            temperature = data["value"]["temperature"]
        except (KeyError, TypeError) as err:
            raise ScheduleDataError(f"Malformed switch point: {data!r}") from err
        if not _is_int(minutes) or not _is_number(temperature):
            raise ScheduleDataError(f"Malformed switch point: {data!r}")
        # Refused here rather than when shown: a minute outside the day could
        # not be sent to the card, and only this room should fail, not all.
        if not 0 <= minutes < MINUTES_PER_DAY:
            raise ScheduleDataError(f"Switch point outside of the day: {data!r}")
        return cls(minutes=minutes, temperature=float(temperature))

    def to_api(self) -> dict[str, Any]:
        """Return the controller representation."""
        return {
            "startTimeMinutes": self.minutes,
            "value": {
                "@type": SWITCH_POINT_VALUE_TYPE,
                "temperature": float(self.temperature),
            },
        }

    @classmethod
    def from_ws(cls, data: Any) -> SwitchPoint:
        """Parse a websocket entry ``{"time": "HH:MM", "temperature": 21.5}``."""
        if not isinstance(data, Mapping):
            raise ScheduleValidationError(f"Switch point {data!r} is not an object")
        if "time" not in data or "temperature" not in data:
            raise ScheduleValidationError(
                f"Switch point {dict(data)!r} needs 'time' and 'temperature'"
            )
        temperature = data["temperature"]
        if not _is_number(temperature):
            raise ScheduleValidationError(
                f"Temperature {temperature!r} at {data['time']} is not a number"
            )
        return cls(
            minutes=time_to_minutes(data["time"]), temperature=float(temperature)
        )

    def to_ws(self) -> dict[str, Any]:
        """Return the websocket representation."""
        return {"time": self.time, "temperature": self.temperature}


def _is_int(value: object) -> TypeGuard[int]:
    """Whether ``value`` is an int (bool excluded, JSON true is no minute)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> TypeGuard[int | float]:
    """Whether ``value`` is an int or float (bool excluded)."""
    return isinstance(value, int | float) and not isinstance(value, bool)


def validate_profiles(profiles: Profiles) -> None:
    """Raise ScheduleValidationError unless ``profiles`` may be written.

    Rules: every weekday present and nothing else, at least one switch point
    per day, the first one at 00:00, start times strictly ascending, below
    24:00 and on the 5-minute raster, temperatures 5.0-30.0 °C in 0.5 steps.
    The maximum number of switch points per day is unknown (9 were seen) and
    therefore not checked.
    """
    unknown = sorted(set(profiles) - set(DAYS))
    if unknown:
        raise ScheduleValidationError(f"Unknown day(s): {', '.join(unknown)}")
    missing = [day for day in DAYS if day not in profiles]
    if missing:
        raise ScheduleValidationError(f"Missing day(s): {', '.join(missing)}")
    for day in DAYS:
        _validate_day(day, profiles[day])


def _validate_day(day: str, points: tuple[SwitchPoint, ...]) -> None:
    if not points:
        raise ScheduleValidationError(f"{day}: at least one switch point is needed")
    if points[0].minutes != 0:
        raise ScheduleValidationError(f"{day}: the first switch point must be 00:00")
    previous: int | None = None
    for point in points:
        _validate_start(day, point.minutes, previous)
        _validate_temperature(day, point)
        previous = point.minutes


def _validate_start(day: str, minutes: int, previous: int | None) -> None:
    if not _is_int(minutes) or not 0 <= minutes < MINUTES_PER_DAY:
        raise ScheduleValidationError(
            f"{day}: start minute {minutes!r} is outside of the day"
        )
    if minutes % TIME_STEP_MINUTES:
        raise ScheduleValidationError(
            f"{day}: {minutes_to_time(minutes)} is not on the "
            f"{TIME_STEP_MINUTES}-minute raster"
        )
    if previous is not None and minutes <= previous:
        raise ScheduleValidationError(
            f"{day}: switch points must be strictly ascending "
            f"({minutes_to_time(minutes)} after {minutes_to_time(previous)})"
        )


def _validate_temperature(day: str, point: SwitchPoint) -> None:
    temperature = point.temperature
    if not _is_number(temperature) or not (
        MIN_TEMPERATURE <= temperature <= MAX_TEMPERATURE
    ):
        raise ScheduleValidationError(
            f"{day} {point.time}: temperature {temperature!r} is outside of "
            f"{MIN_TEMPERATURE}-{MAX_TEMPERATURE} °C"
        )
    steps = temperature / TEMPERATURE_STEP
    if abs(steps - round(steps)) > 1e-9:
        raise ScheduleValidationError(
            f"{day} {point.time}: temperature {temperature} is not a multiple "
            f"of {TEMPERATURE_STEP} °C"
        )


def profiles_from_ws(data: Any) -> dict[str, tuple[SwitchPoint, ...]]:
    """Parse and validate websocket profiles ``{"MONDAY": [...], ...}``."""
    if not isinstance(data, Mapping):
        raise ScheduleValidationError("Profiles must be an object keyed by day")
    profiles: dict[str, tuple[SwitchPoint, ...]] = {}
    for day, points in data.items():
        if not isinstance(points, list | tuple):
            raise ScheduleValidationError(f"{day}: switch points must be a list")
        profiles[day] = tuple(SwitchPoint.from_ws(point) for point in points)
    validate_profiles(profiles)
    return profiles


def profiles_to_ws(profiles: Profiles) -> dict[str, list[dict[str, Any]]]:
    """Return profiles in the websocket shape, weekdays in order."""
    ordered = [day for day in DAYS if day in profiles]
    ordered += [day for day in profiles if day not in DAYS]
    return {day: [point.to_ws() for point in profiles[day]] for day in ordered}


@dataclass(frozen=True, slots=True)
class Schedule:
    """One heating schedule (weekly plan) of a room."""

    id: str
    name: str | None
    schedule_type: str | None
    profiles: Profiles
    raw: Mapping[str, Any] = field(repr=False, compare=False)
    """The object as read from the controller, kept for write-back."""
    room_id: str | None = field(default=None, compare=False)
    """The room the schedule was read from; the client writes it only there."""

    @classmethod
    def from_api(cls, data: Any, room_id: str | None = None) -> Schedule:
        """Parse one ``scheduleData`` object, read from ``room_id`` if given."""
        if not isinstance(data, Mapping):
            raise ScheduleDataError(f"Schedule is not an object: {data!r}")
        schedule_id = data.get("id")
        if not isinstance(schedule_id, str) or not schedule_id:
            raise ScheduleDataError("Schedule without id")
        name = data.get("name")
        extensions = data.get("attributeExtensionMap")
        schedule_type = (
            extensions.get("ScheduleType") if isinstance(extensions, Mapping) else None
        )
        return cls(
            id=schedule_id,
            name=name if isinstance(name, str) else None,
            schedule_type=schedule_type if isinstance(schedule_type, str) else None,
            profiles=_parse_api_profiles(schedule_id, data.get("profiles")),
            raw=copy.deepcopy(dict(data)),
            room_id=room_id,
        )

    @property
    def is_system(self) -> bool:
        """Whether this is the controller's built-in SYSTEM schedule."""
        return self.schedule_type == SCHEDULE_TYPE_SYSTEM

    @property
    def is_read_only(self) -> bool:
        """Whether writing is refused (writing SYSTEM schedules is untested)."""
        return self.is_system

    @property
    def display_name(self) -> str | None:
        """The name without surrounding whitespace, None if empty."""
        if self.name is None:
            return None
        return self.name.strip() or None

    def with_profiles(self, profiles: Profiles) -> Schedule:
        """Return a copy with validated new profiles (raw payload kept).

        Raises ScheduleValidationError for profiles that break a controller rule.
        """
        validate_profiles(profiles)
        return Schedule(
            id=self.id,
            name=self.name,
            schedule_type=self.schedule_type,
            profiles={day: tuple(profiles[day]) for day in DAYS},
            raw=self.raw,
            room_id=self.room_id,
        )

    def to_api_payload(self, profiles: Profiles | None = None) -> dict[str, Any]:
        """Build the PUT body: the object as read, only ``profiles`` replaced.

        Every other field (``@type``, ``name`` including trailing spaces,
        ``iconId``, ``attributeExtensionMap`` and anything unknown) is kept,
        as are unknown fields inside each day's profile object.

        Raises ScheduleReadOnlyError for SYSTEM schedules and
        ScheduleValidationError for profiles that break a controller rule.
        """
        if self.is_read_only:
            raise ScheduleReadOnlyError(
                f"Schedule {self.id} is a SYSTEM schedule and is not written"
            )
        new_profiles = self.profiles if profiles is None else profiles
        validate_profiles(new_profiles)
        payload = copy.deepcopy(dict(self.raw))
        payload["profiles"] = self._api_profiles(new_profiles)
        return payload

    def _api_profiles(self, profiles: Profiles) -> list[dict[str, Any]]:
        """Build ``profiles``, keeping unknown fields of each day's object."""
        original_days = {
            profile["day"]: profile
            for profile in self.raw.get("profiles", [])
            if isinstance(profile, Mapping) and isinstance(profile.get("day"), str)
        }
        api_profiles = []
        for day in DAYS:
            profile = copy.deepcopy(dict(original_days.get(day, {})))
            profile["day"] = day
            profile["switchPoints"] = [point.to_api() for point in profiles[day]]
            api_profiles.append(profile)
        return api_profiles

    def to_ws(self, label: str | None = None) -> dict[str, Any]:
        """Return the websocket representation."""
        result: dict[str, Any] = {
            "id": self.id,
            "name": self.display_name,
            "type": self.schedule_type,
            "read_only": self.is_read_only,
            "profiles": profiles_to_ws(self.profiles),
        }
        if label is not None:
            result["label"] = label
        return result


def _parse_api_profiles(
    schedule_id: str, raw_profiles: Any
) -> dict[str, tuple[SwitchPoint, ...]]:
    """Parse a schedule's ``profiles`` list into switch points per day."""
    if not isinstance(raw_profiles, list):
        raise ScheduleDataError(f"Schedule {schedule_id} has no profiles list")
    profiles: dict[str, tuple[SwitchPoint, ...]] = {}
    for profile in raw_profiles:
        if not isinstance(profile, Mapping) or not isinstance(profile.get("day"), str):
            raise ScheduleDataError(
                f"Schedule {schedule_id} has a malformed profile: {profile!r}"
            )
        points = profile.get("switchPoints")
        if not isinstance(points, list):
            raise ScheduleDataError(
                f"Schedule {schedule_id}, {profile['day']}: no switchPoints list"
            )
        profiles[profile["day"]] = tuple(SwitchPoint.from_api(p) for p in points)
    return profiles


def schedule_labels(schedules: Iterable[Schedule]) -> dict[str, str]:
    """Return a unique, human-readable label per schedule id.

    SYSTEM schedule -> "System"; named -> trimmed name; unnamed ->
    "Plan <first 4 characters of the id>". Repeated labels get " (2)",
    " (3)", ... by ascending schedule id: the controller's order is not
    stable, and "(2)" must keep naming the same schedule.
    """
    labels: dict[str, str] = {}
    used: set[str] = set()
    for schedule in sorted(schedules, key=lambda schedule: schedule.id):
        if schedule.is_system:
            base = SYSTEM_LABEL
        else:
            base = schedule.display_name or f"{UNNAMED_LABEL_PREFIX} {schedule.id[:4]}"
        label = base
        counter = 1
        while label in used:
            counter += 1
            label = f"{base} ({counter})"
        used.add(label)
        labels[schedule.id] = label
    return labels


def _sort_key(text: str) -> str:
    """Case- and accent-insensitive key, so "Äpfel" sorts next to "apple"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


@dataclass(frozen=True, slots=True)
class Room:
    """A room as listed by ``GET /rooms``."""

    id: str
    name: str
    icon_id: str | None = None

    @classmethod
    def from_api(cls, data: Any) -> Room:
        """Parse one entry of ``GET /rooms``."""
        if not isinstance(data, Mapping) or not isinstance(data.get("id"), str):
            raise ScheduleDataError(f"Malformed room: {data!r}")
        name = data.get("name")
        icon_id = data.get("iconId")
        return cls(
            id=data["id"],
            name=name.strip() if isinstance(name, str) and name.strip() else data["id"],
            icon_id=icon_id if isinstance(icon_id, str) else None,
        )


@dataclass(frozen=True, slots=True)
class RoomSchedules:
    """All heating schedules of one room."""

    room_id: str
    active_schedule_id: str | None
    has_free_slots: bool
    schedules: tuple[Schedule, ...]

    @classmethod
    def from_api(cls, room_id: str, data: Any) -> RoomSchedules:
        """Parse ``GET /climate/schedule/roomClimateControl_<room>/HEATING``.

        Rooms without schedules return ``scheduleData: []`` and no
        ``activeScheduleId``.
        """
        if not isinstance(data, Mapping):
            raise ScheduleDataError(f"Room {room_id}: schedule data is not an object")
        raw_schedules = data.get("scheduleData", [])
        if not isinstance(raw_schedules, list):
            raise ScheduleDataError(f"Room {room_id}: scheduleData is not a list")
        active = data.get("activeScheduleId")
        return cls(
            room_id=room_id,
            active_schedule_id=active if isinstance(active, str) and active else None,
            has_free_slots=bool(data.get("hasFreeScheduleSlots", False)),
            schedules=tuple(
                Schedule.from_api(item, room_id=room_id) for item in raw_schedules
            ),
        )

    def get(self, schedule_id: str) -> Schedule | None:
        """Return the schedule with this id, if any."""
        return next((s for s in self.schedules if s.id == schedule_id), None)

    @property
    def active_schedule(self) -> Schedule | None:
        """The active schedule, if the room has one."""
        if self.active_schedule_id is None:
            return None
        return self.get(self.active_schedule_id)

    @property
    def labels(self) -> dict[str, str]:
        """Unique labels per schedule id, see :func:`schedule_labels`."""
        return schedule_labels(self.schedules)

    @property
    def sorted_labels(self) -> list[str]:
        """Labels for pick lists: named plans A-Z, then unnamed, then SYSTEM.

        The controller's own order is not stable: a firmware update was seen
        to reorder ``scheduleData``.
        """
        labels = self.labels

        def key(schedule: Schedule) -> tuple[bool, bool, str, str]:
            label = labels[schedule.id]
            return (
                schedule.is_system,
                schedule.display_name is None,
                _sort_key(label),
                label,
            )

        return [labels[schedule.id] for schedule in sorted(self.schedules, key=key)]

    def schedule_by_label(self, label: str) -> Schedule | None:
        """Return the schedule shown under ``label``, if any."""
        for schedule_id, candidate in self.labels.items():
            if candidate == label:
                return self.get(schedule_id)
        return None


@dataclass(frozen=True, slots=True)
class NextChange:
    """The next setpoint change announced by the controller."""

    time: datetime
    temperature: float | None

    def to_ws(self) -> dict[str, Any]:
        """Return the websocket representation."""
        return {"time": self.time.isoformat(), "temperature": self.temperature}


@dataclass(frozen=True, slots=True)
class ClimateState:
    """State of the ``RoomClimateControl`` service of a room."""

    operation_mode: str | None
    setpoint_temperature: float | None
    active_schedule_id: str | None
    next_change: NextChange | None
    raw: Mapping[str, Any] = field(repr=False, compare=False)

    @classmethod
    def from_api(cls, data: Any) -> ClimateState:
        """Parse the service response (``DeviceServiceData``) or its ``state``."""
        if not isinstance(data, Mapping):
            raise ScheduleDataError("Climate state is not an object")
        state = data.get("state", data)
        if not isinstance(state, Mapping):
            raise ScheduleDataError("Climate state is not an object")
        mode = state.get("operationMode")
        setpoint = state.get("setpointTemperature")
        active = state.get("activeScheduleId")
        return cls(
            operation_mode=mode if isinstance(mode, str) else None,
            setpoint_temperature=float(setpoint) if _is_number(setpoint) else None,
            active_schedule_id=active if isinstance(active, str) and active else None,
            next_change=_parse_next_change(state),
            raw=copy.deepcopy(dict(state)),
        )


@dataclass(frozen=True, slots=True)
class TemperatureLevel:
    """State of the ``TemperatureLevel`` service of a room: the measured temperature."""

    temperature: float | None

    @classmethod
    def from_api(cls, data: Any) -> TemperatureLevel:
        """Parse the service response (``DeviceServiceData``) or its ``state``.

        Seen 2026-12-11: ``{"@type": "temperatureLevelState", "temperature": 23.6}``,
        the value the Bosch app shows as measured temperature of the room.
        """
        if not isinstance(data, Mapping):
            raise ScheduleDataError("Temperature level is not an object")
        state = data.get("state", data)
        if not isinstance(state, Mapping):
            raise ScheduleDataError("Temperature level is not an object")
        temperature = state.get("temperature")
        return cls(temperature=float(temperature) if _is_number(temperature) else None)


def _parse_next_change(state: Mapping[str, Any]) -> NextChange | None:
    """Read ``nextChange``; fall back to the top-level change time.

    Not present e.g. while a window is open (ventilation mode), seen 2026-12-08.
    """
    next_change = state.get("nextChange")
    if not isinstance(next_change, Mapping):
        next_change = {}
    when = next_change.get("nextSetPointTemperatureChange") or state.get(
        "nextSetPointTemperatureChange"
    )
    if not isinstance(when, str):
        return None
    try:
        time = datetime.fromisoformat(when)
    except ValueError:
        return None
    if time.tzinfo is None:
        return None
    temperature = next_change.get("nextSetpointTemperature")
    return NextChange(
        time=time,
        temperature=float(temperature) if _is_number(temperature) else None,
    )
