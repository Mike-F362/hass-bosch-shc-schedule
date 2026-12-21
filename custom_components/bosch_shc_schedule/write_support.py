"""What the websocket API and the actions share: rooms and error translation.

Errors of the Home Assistant-free core become Home Assistant errors with a
translation key here, in one place. The key doubles as the websocket error
``code``, so the card and the actions report the same causes.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .api import BoschShcError
from .backup import BackupError, BackupNotFoundError, NothingToRestoreError
from .changes import PartlyWrittenError, ScheduleChangedError, ScheduleNotFoundError
from .const import DOMAIN
from .coordinator import BoschShcScheduleCoordinator
from .models import ScheduleError, ScheduleReadOnlyError, ScheduleValidationError

# Websocket error codes = translation keys of the exceptions.
ERROR_NOT_LOADED = "not_loaded"
ERROR_ROOM_NOT_FOUND = "room_not_found"
ERROR_SCHEDULE_NOT_FOUND = "schedule_not_found"
ERROR_SCHEDULE_READ_ONLY = "schedule_read_only"
ERROR_INVALID_SCHEDULE = "invalid_schedule"
ERROR_SCHEDULE_CHANGED = "schedule_changed"
ERROR_BACKUP_NOT_FOUND = "backup_not_found"
ERROR_BACKUP_FAILED = "backup_failed"
ERROR_NOTHING_TO_RESTORE = "nothing_to_restore"
ERROR_WRITE_FAILED = "write_failed"
ERROR_PARTLY_WRITTEN = "partly_written"

# Errors of the Home Assistant-free core that translated_errors knows.
WRITE_ERRORS = (ScheduleError, BackupError, BoschShcError)


def loaded_coordinators(hass: HomeAssistant) -> list[BoschShcScheduleCoordinator]:
    """Coordinators of all loaded entries; raise if there is none."""
    coordinators = [
        entry.runtime_data for entry in hass.config_entries.async_loaded_entries(DOMAIN)
    ]
    if not coordinators:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key=ERROR_NOT_LOADED
        )
    return coordinators


def coordinator_for_room(
    hass: HomeAssistant, room_id: str
) -> BoschShcScheduleCoordinator:
    """The coordinator that knows ``room_id`` (a room with schedules).

    With several controllers, room ids can repeat; the first entry wins.
    """
    for coordinator in loaded_coordinators(hass):
        if room_id in coordinator.data:
            return coordinator
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=ERROR_ROOM_NOT_FOUND,
        translation_placeholders={"room": room_id},
    )


@contextmanager
def translated_errors() -> Iterator[None]:
    """Raise errors of a write as Home Assistant errors with a translation key.

    Wrong input and stale state are ServiceValidationError (the user can fix
    them); a failing controller or file system is HomeAssistantError, and so
    is a write that stopped halfway: its message names what was written.
    """
    try:
        yield
    except PartlyWrittenError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=ERROR_PARTLY_WRITTEN,
            translation_placeholders={
                "written": ", ".join(err.written),
                "error": str(err.cause),
            },
        ) from err
    except ScheduleChangedError as err:
        raise _validation_error(ERROR_SCHEDULE_CHANGED, err) from err
    except ScheduleNotFoundError as err:
        raise _validation_error(ERROR_SCHEDULE_NOT_FOUND, err) from err
    except ScheduleReadOnlyError as err:
        raise _validation_error(ERROR_SCHEDULE_READ_ONLY, err) from err
    except ScheduleValidationError as err:
        raise _validation_error(ERROR_INVALID_SCHEDULE, err) from err
    except BackupNotFoundError as err:
        raise _validation_error(ERROR_BACKUP_NOT_FOUND, err) from err
    except NothingToRestoreError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key=ERROR_NOTHING_TO_RESTORE,
            translation_placeholders={"room": err.room},
        ) from err
    except BackupError as err:
        raise _failure(ERROR_BACKUP_FAILED, err) from err
    except BoschShcError as err:
        raise _failure(ERROR_WRITE_FAILED, err) from err


def _validation_error(key: str, err: Exception) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={"error": str(err)},
    )


def _failure(key: str, err: Exception) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders={"error": str(err)},
    )
