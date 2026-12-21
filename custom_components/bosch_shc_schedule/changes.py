"""Changes to a schedule's profiles, worked out on the schedule as just read.

No Home Assistant imports. The coordinator re-reads the room right before a
write and hands the current schedule to a :data:`ProfilesChange`, so a change
never builds on stale data: replacing two days keeps the other five exactly as
the controller has them now, and an editor's expected state can be compared
with the controller's.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any, Final

from .models import (
    DAYS,
    Profiles,
    RoomSchedules,
    Schedule,
    ScheduleError,
    ScheduleValidationError,
    SwitchPoint,
    validate_profiles,
)

# Home Assistant's time selector sends "HH:MM:SS"; switch points have no seconds.
_TIME_WITH_ZERO_SECONDS: Final = re.compile(r"([0-9]{2}:[0-9]{2}):00")

type ProfilesChange = Callable[[Schedule], Profiles]
"""Returns the new profiles of a schedule from its current state."""


class ScheduleNotFoundError(ScheduleError):
    """The room has no schedule with that id (any more)."""


class ScheduleChangedError(ScheduleError):
    """The schedule differs from the state the editor started from."""


def replace_profiles(
    profiles: Profiles, expected: Profiles | None = None
) -> ProfilesChange:
    """Replace all profiles; refuse if the schedule is no longer ``expected``.

    ``expected`` is the state an editor loaded. If someone changed the
    schedule since (e.g. in the Bosch app), writing would silently discard
    that change, so ScheduleChangedError is raised instead.
    """

    def change(schedule: Schedule) -> Profiles:
        if expected is not None and not same_profiles(schedule.profiles, expected):
            raise ScheduleChangedError(
                f"Schedule {schedule.id} was changed since it was loaded"
            )
        return profiles

    return change


def replace_days(
    days: Iterable[str], switch_points: Sequence[SwitchPoint]
) -> ProfilesChange:
    """Give each of ``days`` the ``switch_points``; keep the other days.

    Raises ScheduleValidationError for an unknown day or no switch points.
    Points are sorted by time; the rules are checked before writing.
    """
    days = tuple(days)
    unknown = sorted(set(days) - set(DAYS))
    if unknown:
        raise ScheduleValidationError(f"Unknown day(s): {', '.join(unknown)}")
    if not days:
        raise ScheduleValidationError("At least one day is needed")
    points = tuple(sorted(switch_points, key=lambda point: point.minutes))
    if not points:
        raise ScheduleValidationError("At least one switch point is needed")

    def change(schedule: Schedule) -> Profiles:
        profiles = dict(schedule.profiles)
        for day in days:
            profiles[day] = points
        return profiles

    return change


def same_profiles(current: Profiles, other: Profiles) -> bool:
    """Whether both have the same days with the same switch points."""
    return {day: tuple(points) for day, points in current.items()} == {
        day: tuple(points) for day, points in other.items()
    }


def profiles_from_ws_unchecked(data: Any) -> dict[str, tuple[SwitchPoint, ...]]:
    """Parse websocket profiles without checking the controller's rules.

    For a state to compare with, not to write: what the controller holds may
    not meet the rules this integration enforces on writes.
    Raises ScheduleValidationError if the shape is wrong.
    """
    if not isinstance(data, Mapping):
        raise ScheduleValidationError("Profiles must be an object keyed by day")
    profiles: dict[str, tuple[SwitchPoint, ...]] = {}
    for day, points in data.items():
        if not isinstance(points, list | tuple):
            raise ScheduleValidationError(f"{day}: switch points must be a list")
        profiles[day] = tuple(SwitchPoint.from_ws(point) for point in points)
    return profiles


def switch_points_from_service(
    points: Iterable[Mapping[str, Any]],
) -> list[SwitchPoint]:
    """Parse ``[{time, temperature}]``; time as "HH:MM" or "HH:MM:00".

    Raises ScheduleValidationError for a malformed entry.
    """
    parsed = []
    for point in points:
        time = point.get("time")
        if isinstance(time, str) and (match := _TIME_WITH_ZERO_SECONDS.fullmatch(time)):
            time = match.group(1)
        parsed.append(SwitchPoint.from_ws({**point, "time": time}))
    return parsed


class PartlyWrittenError(Exception):
    """A write of several parts stopped after some of them were written.

    ``written`` names the parts already written (rooms or schedules);
    ``cause`` is the error that stopped the rest.
    """

    def __init__(self, written: Sequence[str], cause: Exception) -> None:
        super().__init__(f"Stopped after writing {', '.join(written)}: {cause}")
        self.written = tuple(written)
        self.cause = cause


@dataclass(frozen=True, slots=True)
class RestoreStep:
    """One schedule to write back during a restore."""

    schedule: Schedule
    """The schedule as the controller has it now."""
    profiles: Profiles
    """Its profiles as backed up."""


class SkipReason(StrEnum):
    """Why a restore leaves a backed-up schedule alone."""

    UNCHANGED = "unchanged"
    DELETED = "deleted"
    """The schedule no longer exists on the controller."""
    READ_ONLY = "read_only"
    """A SYSTEM schedule, never written."""
    INVALID = "invalid"
    """The backed-up profiles break a rule checked before every write."""


@dataclass(frozen=True, slots=True)
class SkippedSchedule:
    """A backed-up schedule a restore does not write."""

    schedule_id: str
    reason: SkipReason
    detail: str | None = None
    """For INVALID: the rule the profiles break."""


@dataclass(frozen=True, slots=True)
class RestorePlan:
    """What a restore writes and what it leaves alone, decided per schedule."""

    steps: tuple[RestoreStep, ...]
    skipped: tuple[SkippedSchedule, ...]


def restore_plan(current: RoomSchedules, backed_up: RoomSchedules) -> RestorePlan:
    """Which schedules a restore has to write, checked before anything is.

    Only schedules whose profiles differ are written; the active schedule is
    not changed. Schedules deleted since the backup, SYSTEM schedules and
    backed-up profiles that break a rule are skipped one by one, so one plan
    the controller held off the rules does not block the others.
    """
    steps: list[RestoreStep] = []
    skipped: list[SkippedSchedule] = []
    for old in backed_up.schedules:
        now = current.get(old.id)
        skip = _skip(now, old)
        if skip is not None:
            skipped.append(skip)
        elif now is not None:
            steps.append(RestoreStep(schedule=now, profiles=old.profiles))
    return RestorePlan(steps=tuple(steps), skipped=tuple(skipped))


def _skip(now: Schedule | None, old: Schedule) -> SkippedSchedule | None:
    """Why ``old`` is not written back over ``now``; None if it is."""
    if now is None:
        return SkippedSchedule(old.id, SkipReason.DELETED)
    if same_profiles(now.profiles, old.profiles):
        return SkippedSchedule(old.id, SkipReason.UNCHANGED)
    if now.is_read_only or old.is_read_only:
        return SkippedSchedule(old.id, SkipReason.READ_ONLY)
    try:
        validate_profiles(old.profiles)
    except ScheduleValidationError as err:
        return SkippedSchedule(old.id, SkipReason.INVALID, str(err))
    return None
