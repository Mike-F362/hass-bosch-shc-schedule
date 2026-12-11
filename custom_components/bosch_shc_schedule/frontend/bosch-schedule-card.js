/*
 * bosch-schedule-card
 *
 * Lovelace card to view and edit the heating schedules of a Bosch Smart Home
 * Controller through the websocket API of the bosch_shc_schedule integration.
 *
 * Single file, no build step, no external imports. Served by the integration.
 *
 * Websocket commands used:
 *   bosch_shc_schedule/rooms                                     -> [room]
 *   bosch_shc_schedule/update   {room_id, schedule_id, profiles,
 *                                expected_profiles}               -> room (admin)
 *   bosch_shc_schedule/activate {room_id, schedule_id}           -> room (admin)
 *
 * room = {room_id, name, active_schedule_id, has_free_slots,
 *         next_change: {time, temperature} | null,
 *         setpoint_temperature: number | null, current_temperature: number | null,
 *         climate_entity_id: string | null,
 *         schedules: [{id, name, type, profiles: {MONDAY: [{time, temperature}], ...}}]}
 *
 * Options:
 *   layout: single (default) | overview  - one room with a picker, or all rooms as tiles
 *   room: room_id                        - single: room selected at first
 *   title: string                        - card title
 *   min_tile_width: 240..1200            - overview: minimum tile width in px (default 360)
 *   extra_climates: [climate.x | {entity, name?, note?}]
 *                                        - overview: plain tiles for thermostats outside the
 *                                          controller (values from HA, tap opens more-info)
 */
(() => {
  "use strict";

  const CARD_TYPE = "bosch-schedule-card";
  const CARD_VERSION = "0.5.1";
  const DOCUMENTATION_URL = "https://github.com/Mike-F362/hass-bosch-shc-schedule";

  const DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"];
  const SYSTEM_SCHEDULE_TYPE = "SYSTEM";
  const MINUTES_PER_HOUR = 60;
  const HOURS_PER_DAY = 24;
  const MINUTES_PER_DAY = HOURS_PER_DAY * MINUTES_PER_HOUR;
  const MS_PER_MINUTE = 60000;
  const RASTER_MINUTES = 15;
  const MINUTE_CHOICES = [0, 15, 30, 45];
  const MIN_TEMP = 5;
  const MAX_TEMP = 30;
  const TEMP_STEP = 0.5;
  const DEFAULT_TEMP = 20;
  const FLOAT_TOLERANCE = 1e-9;
  const MINUTES_PER_HALF_HOUR = 30;
  const MAJOR_TICK_HOURS = 6;
  const OVERVIEW_TICK_MINUTES = MINUTES_PER_HALF_HOUR; // axis strokes of a closed tile
  const EDITOR_TICK_MINUTES = RASTER_MINUTES; // axis strokes wherever schedules are edited
  const LAYOUT_SINGLE = "single";
  const LAYOUT_OVERVIEW = "overview";
  const LAYOUTS = [LAYOUT_SINGLE, LAYOUT_OVERVIEW];
  const DEFAULT_MIN_TILE_WIDTH = 360;
  const CLIMATE_ENTITY_ID = /^climate\.[a-z0-9_]+$/;
  const UNAVAILABLE_STATES = ["unavailable", "unknown"];
  const MIN_TILE_WIDTH_RANGE = [240, 1200];
  const REFRESH_MIN_INTERVAL_MS = 10000;
  const SUCCESS_NOTICE_MS = 4000;
  const NBSP = " ";
  const DEGREE = `${NBSP}°C`;

  const STRINGS = {
    en: {
      title: "Heating schedules",
      room: "Room",
      schedule: "Schedule",
      active: "active",
      badge_active: "Active",
      badge_inactive: "Inactive",
      badge_system: "Predefined",
      predefined: "predefined",
      badge_read_only: "Read-only",
      active_schedule: "Active schedule",
      no_active_schedule: "none",
      next_change: "Next change",
      unnamed: "(unnamed)",
      loading: "Loading schedules…",
      refresh: "Reload schedules",
      retry: "Try again",
      load_error: "Could not load schedules: {msg}",
      no_rooms: "No rooms with heating schedules found.",
      no_schedules: "This room has no heating schedules.",
      read_only_user: "Read-only: only administrators can edit and activate schedules.",
      read_only_system: "Predefined schedule – read-only.",
      activate: "Activate",
      activate_confirm: "Activate schedule “{schedule}” for {room} now?",
      activate_yes: "Yes, activate",
      activating: "Activating…",
      activate_dirty: "Save or discard your changes before activating.",
      activated: "Schedule “{schedule}” is now active.",
      activate_error: "Activation failed: {msg}. Try again.",
      cancel: "Cancel",
      close: "Close",
      close_day: "Close {day}",
      day_has_errors: "contains errors",
      hour_n: "Hour of switch point {n}",
      minute_n: "Minute of switch point {n}",
      temperature_n: "Temperature of switch point {n} in °C",
      decrease_n: "Lower temperature of switch point {n}",
      increase_n: "Raise temperature of switch point {n}",
      delete_n: "Delete switch point {n}",
      add_point: "Add switch point",
      no_room_for_point: "No free 15-minute slot left on this day. Delete or move a switch point first.",
      first_fixed: "The first switch point is fixed at 00:00.",
      until: "until {time}",
      copy_to: "Copy this day to",
      copy_all: "All",
      copy_none_btn: "None",
      copy_btn: "Copy day",
      copied: "Copied to {days}. Not saved yet.",
      copy_none: "Select at least one day to copy to.",
      copy_invalid: "Fix the errors of this day before copying it.",
      unsaved: "Unsaved changes",
      save: "Save",
      saving: "Saving…",
      discard: "Discard",
      discard_confirm: "Discard all unsaved changes to this schedule?",
      discard_yes: "Yes, discard",
      saved: "Schedule saved.",
      save_invalid: "Cannot save yet: fix the marked errors first.",
      save_error: "Saving failed: {msg}. Your changes are kept – try again.",
      switch_confirm: "Discard the unsaved changes to “{schedule}”?",
      switch_yes: "Discard and switch",
      close_yes: "Discard and close",
      edit_room_label: "Edit the schedules of {room}",
      view_room_label: "Show the schedules of {room}",
      close_room_label: "Close {room}",
      current_temp: "Now",
      setpoint_temp: "Target",
      details: "Details",
      details_label: "Show details of {name}",
      thermostat_label: "Open the thermostat of {room}",
      mode: "Mode",
      status: "Status",
      unavailable: "unavailable",
      entity_missing: "entity not found",
      external_schedule: "Schedule is kept in the device or its own app, not here.",
      no_data: "no data",
      err_empty: "The day has no switch points. Add one.",
      err_first: "The first switch point must be at 00:00.",
      err_time: "Switch point {n}: invalid time. Pick hour and minute.",
      err_raster: "Switch point {n}: {time} is not on the 15-minute raster. Pick :00, :15, :30 or :45.",
      err_order: "Switch point {n}: {time} must be later than {prev}.",
      err_temp_missing: `Switch point {n}: enter a temperature between 5 and 30${DEGREE}.`,
      err_temp_range: `Switch point {n}: {temp}${DEGREE} is outside the allowed 5–⁠30${DEGREE}.`,
      err_temp_step: `Switch point {n}: {temp}${DEGREE} is not allowed; use steps of 0.5${DEGREE}.`,
      days_long: ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
      days_short: ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"],
      card_name: "Bosch heating schedules",
      card_description:
        "View and edit the heating schedules of the Bosch Smart Home Controller, including inactive ones.",
    },
    de: {
      title: "Heizpläne",
      room: "Raum",
      schedule: "Plan",
      active: "aktiv",
      badge_active: "Aktiv",
      badge_inactive: "Inaktiv",
      badge_system: "Vordefiniert",
      predefined: "vordefiniert",
      badge_read_only: "Nur lesen",
      active_schedule: "Aktiver Plan",
      no_active_schedule: "keiner",
      next_change: "Nächster Wechsel",
      unnamed: "(ohne Name)",
      loading: "Heizpläne werden geladen …",
      refresh: "Heizpläne neu laden",
      retry: "Erneut versuchen",
      load_error: "Heizpläne konnten nicht geladen werden: {msg}",
      no_rooms: "Keine Räume mit Heizplänen gefunden.",
      no_schedules: "Dieser Raum hat keine Heizpläne.",
      read_only_user: "Nur lesen: Nur Administratoren können Pläne bearbeiten und aktivieren.",
      read_only_system: "Vordefinierter Plan – nur lesen.",
      activate: "Aktivieren",
      activate_confirm: "Plan „{schedule}“ jetzt für {room} aktivieren?",
      activate_yes: "Ja, aktivieren",
      activating: "Wird aktiviert …",
      activate_dirty: "Vor dem Aktivieren speichern oder verwerfen.",
      activated: "Plan „{schedule}“ ist jetzt aktiv.",
      activate_error: "Aktivieren fehlgeschlagen: {msg}. Versuche es erneut.",
      cancel: "Abbrechen",
      close: "Schließen",
      close_day: "{day} schließen",
      day_has_errors: "enthält Fehler",
      hour_n: "Stunde von Schaltpunkt {n}",
      minute_n: "Minute von Schaltpunkt {n}",
      temperature_n: "Temperatur von Schaltpunkt {n} in °C",
      decrease_n: "Temperatur von Schaltpunkt {n} senken",
      increase_n: "Temperatur von Schaltpunkt {n} erhöhen",
      delete_n: "Schaltpunkt {n} löschen",
      add_point: "Schaltpunkt hinzufügen",
      no_room_for_point:
        "An diesem Tag ist kein 15-Minuten-Platz mehr frei. Lösche oder verschiebe zuerst einen Schaltpunkt.",
      first_fixed: "Der erste Schaltpunkt liegt fest auf 00:00.",
      until: "bis {time}",
      copy_to: "Diesen Tag kopieren nach",
      copy_all: "Alle",
      copy_none_btn: "Keine",
      copy_btn: "Tag kopieren",
      copied: "Nach {days} kopiert. Noch nicht gespeichert.",
      copy_none: "Wähle mindestens einen Tag als Ziel.",
      copy_invalid: "Behebe zuerst die Fehler dieses Tages, dann kopieren.",
      unsaved: "Ungespeicherte Änderungen",
      save: "Speichern",
      saving: "Wird gespeichert …",
      discard: "Verwerfen",
      discard_confirm: "Alle ungespeicherten Änderungen an diesem Plan verwerfen?",
      discard_yes: "Ja, verwerfen",
      saved: "Plan gespeichert.",
      save_invalid: "Speichern noch nicht möglich: Behebe zuerst die markierten Fehler.",
      save_error: "Speichern fehlgeschlagen: {msg}. Deine Änderungen bleiben erhalten – versuche es erneut.",
      switch_confirm: "Ungespeicherte Änderungen an „{schedule}“ verwerfen?",
      switch_yes: "Verwerfen und wechseln",
      close_yes: "Verwerfen und schließen",
      edit_room_label: "Heizpläne von {room} bearbeiten",
      view_room_label: "Heizpläne von {room} anzeigen",
      close_room_label: "{room} schließen",
      current_temp: "Ist",
      setpoint_temp: "Soll",
      details: "Details",
      details_label: "Details von {name} anzeigen",
      thermostat_label: "Thermostat von {room} öffnen",
      mode: "Betriebsart",
      status: "Status",
      unavailable: "nicht verfügbar",
      entity_missing: "Entität nicht gefunden",
      external_schedule: "Zeitplan liegt im Gerät bzw. in dessen eigener App, nicht hier.",
      no_data: "keine Daten",
      err_empty: "Der Tag hat keine Schaltpunkte. Füge einen hinzu.",
      err_first: "Der erste Schaltpunkt muss auf 00:00 liegen.",
      err_time: "Schaltpunkt {n}: ungültige Zeit. Wähle Stunde und Minute.",
      err_raster: "Schaltpunkt {n}: {time} liegt nicht im 15-Minuten-Raster. Wähle :00, :15, :30 oder :45.",
      err_order: "Schaltpunkt {n}: {time} muss später als {prev} sein.",
      err_temp_missing: `Schaltpunkt {n}: Gib eine Temperatur zwischen 5 und 30${DEGREE} ein.`,
      err_temp_range: `Schaltpunkt {n}: {temp}${DEGREE} liegt außerhalb der erlaubten 5–⁠30${DEGREE}.`,
      err_temp_step: `Schaltpunkt {n}: {temp}${DEGREE} ist nicht erlaubt; nur Schritte von 0,5${DEGREE}.`,
      days_long: ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
      days_short: ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
      card_name: "Bosch-Heizpläne",
      card_description:
        "Heizpläne des Bosch Smart Home Controllers ansehen und bearbeiten – auch inaktive Pläne.",
    },
  };

  // Temperature color ramp (cool -> warm). Colors are theme independent; the
  // text color on top of each segment is picked for contrast.
  const TEMP_STOPS = [
    [5, [63, 81, 181]],
    [12, [25, 118, 210]],
    [16, [0, 172, 193]],
    [18, [124, 179, 66]],
    [20, [255, 193, 7]],
    [22, [255, 138, 0]],
    [24, [211, 47, 47]],
    [30, [183, 28, 28]],
  ];
  const DARK_TEXT = { css: "#000000", rgb: [0, 0, 0] }; // pure black closes the contrast gap of mid-luminance colors
  const LIGHT_TEXT = { css: "#ffffff", rgb: [255, 255, 255] };
  const UNKNOWN_TEMP_RGB = [158, 158, 158];

  // ------------------------------------------------------- text and markup

  function pickLanguage(code) {
    return String(code || "").toLowerCase().startsWith("de") ? "de" : "en";
  }

  function fillTemplate(template, params) {
    return String(template).replace(/\{(\w+)\}/g, (match, key) =>
      params && params[key] !== undefined ? String(params[key]) : match,
    );
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function decorativeIcon(symbol) {
    return `<span aria-hidden="true">${symbol}</span>`;
  }

  /**
   * The climate entity the backend linked to a room, if Home Assistant has a
   * state for it (a removed or renamed entity yields no dead button).
   */
  function thermostatEntityId(room, hass) {
    const entityId = room && typeof room.climate_entity_id === "string" ? room.climate_entity_id : "";
    if (!entityId.startsWith("climate.")) return null;
    if (!hass || !hass.states || !hass.states[entityId]) return null;
    return entityId;
  }

  // Material Design glyphs, inline so they render outside Home Assistant too.
  function glyph(path) {
    return (
      '<svg class="glyph" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">' +
      `<path fill="currentColor" d="${path}"/></svg>`
    );
  }
  const THERMOSTAT_ICON = glyph("M15 13V5A3 3 0 0 0 9 5V13A5 5 0 1 0 15 13M12 4A1 1 0 0 1 13 5V8H11V5A1 1 0 0 1 12 4Z");
  const EDIT_ICON = glyph(
    "M20.71 7.04C21.1 6.65 21.1 6 20.71 5.63L18.37 3.29C18 2.9 17.35 2.9 16.96 3.29L15.12 5.12L18.87 8.87M3 17.25V21H6.75L17.81 9.93L14.06 6.18L3 17.25Z",
  );
  const VIEW_ICON = glyph(
    "M12 9A3 3 0 0 0 9 12A3 3 0 0 0 12 15A3 3 0 0 0 15 12A3 3 0 0 0 12 9M12 17A5 5 0 0 1 7 12A5 5 0 0 1 12 7A5 5 0 0 1 17 12A5 5 0 0 1 12 17M12 4.5C7 4.5 2.73 7.61 1 12C2.73 16.39 7 19.5 12 19.5C17 19.5 21.27 16.39 23 12C21.27 7.61 17 4.5 12 4.5Z",
  );
  const CLOSE_ICON = glyph(
    "M19 6.41L17.59 5L12 10.59L6.41 5L5 6.41L10.59 12L5 17.59L6.41 19L12 13.41L17.59 19L19 17.59L13.41 12L19 6.41Z",
  );

  /** Render a button; `labelHtml` must already be escaped. */
  function renderButton({ action, labelHtml, className = "", focusKey = action, disabled = false, ariaLabel, data = {} }) {
    const dataAttrs = Object.entries(data)
      .map(([key, value]) => ` data-${key}="${escapeHtml(value)}"`)
      .join("");
    const labelAttrs = ariaLabel ? ` aria-label="${escapeHtml(ariaLabel)}" title="${escapeHtml(ariaLabel)}"` : "";
    return `<button type="button" class="${className}" data-action="${action}" data-focus="${escapeHtml(
      focusKey,
    )}"${dataAttrs}${labelAttrs}${disabled ? " disabled" : ""}>${labelHtml}</button>`;
  }

  function renderMessage(kind, textHtml, actionsHtml = "") {
    const actions = actionsHtml ? `<span class="actions">${actionsHtml}</span>` : "";
    return `<div class="bar-msg ${kind}"><span class="text">${textHtml}</span>${actions}</div>`;
  }

  function renderErrorList(messages) {
    if (!messages.length) return "";
    return `<ul class="errors">${messages.map((message) => `<li>${escapeHtml(message)}</li>`).join("")}</ul>`;
  }

  /** Weight of an axis stroke at `minutes`: major (every 6 h), hour, half or quarter. */
  function tickLevel(minutes) {
    if (minutes % (MAJOR_TICK_HOURS * MINUTES_PER_HOUR) === 0) return "major";
    if (minutes % MINUTES_PER_HOUR === 0) return "hour";
    if (minutes % MINUTES_PER_HALF_HOUR === 0) return "half";
    return "quarter";
  }

  /**
   * Strokes of the time axis from 0 to 24 h, every `stepMinutes` (a divisor
   * of 60, e.g. 30 or 15). Returns [{minutes, percent, level}].
   */
  function axisTicks(stepMinutes) {
    if (!Number.isInteger(stepMinutes) || stepMinutes <= 0 || MINUTES_PER_HOUR % stepMinutes !== 0) {
      throw new RangeError(`tick step must divide 60 minutes, got ${stepMinutes}`);
    }
    const ticks = [];
    for (let minutes = 0; minutes <= MINUTES_PER_DAY; minutes += stepMinutes) {
      ticks.push({ minutes, percent: (minutes / MINUTES_PER_DAY) * 100, level: tickLevel(minutes) });
    }
    return ticks;
  }

  /**
   * Hour labels 0..24. Every hour gets a label; `odd` ones are only shown in
   * wide containers (CSS), so narrow tiles are labelled every 2 h.
   */
  function axisLabels() {
    return Array.from({ length: HOURS_PER_DAY + 1 }, (_, hour) => ({
      hour,
      percent: (hour / HOURS_PER_DAY) * 100,
      odd: hour % 2 === 1,
      edge: hour === 0 ? "first" : hour === HOURS_PER_DAY ? "last" : null,
    }));
  }

  function renderAxis(tickMinutes) {
    const labels = axisLabels()
      .map(({ hour, percent, odd, edge }) => {
        const classes = ["lbl", odd && "odd", edge].filter(Boolean).join(" ");
        return `<span class="${classes}" style="left:${percent}%">${hour}</span>`;
      })
      .join("");
    const ticks = axisTicks(tickMinutes)
      .map(({ percent, level }) => `<span class="tk ${level}" style="left:${percent}%"></span>`)
      .join("");
    return `<div class="axis" aria-hidden="true">${labels}<span class="ticks">${ticks}</span></div>`;
  }

  function errorMessage(err) {
    if (!err) return "?";
    if (typeof err === "string") return err;
    return err.message || err.code || err.error || JSON.stringify(err);
  }

  // ------------------------------------------------------ time and numbers

  /** Parse "HH:MM" into minutes after midnight, or null when malformed. */
  function parseTime(value) {
    const match = /^(\d{1,2}):(\d{2})$/.exec(String(value ?? ""));
    if (!match) return null;
    const hours = Number(match[1]);
    const minutes = Number(match[2]);
    if (hours >= HOURS_PER_DAY || minutes >= MINUTES_PER_HOUR) return null;
    return hours * MINUTES_PER_HOUR + minutes;
  }

  function formatTime(minutes) {
    const hours = Math.floor(minutes / MINUTES_PER_HOUR);
    const rest = minutes % MINUTES_PER_HOUR;
    return `${String(hours).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
  }

  /** Accept numbers and strings with "." or "," as decimal separator. */
  function parseTemperature(value) {
    if (value === null || value === undefined || value === "") return null;
    const number = typeof value === "number" ? value : Number(String(value).trim().replace(",", "."));
    return Number.isFinite(number) ? number : null;
  }

  function isOnTemperatureGrid(temp) {
    const steps = temp / TEMP_STEP;
    return Math.abs(steps - Math.round(steps)) < FLOAT_TOLERANCE;
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  /** Next temperature for the -/+ buttons; off-grid values snap in the chosen direction. */
  function stepTemperature(current, direction) {
    const base = Number.isFinite(current) ? current : DEFAULT_TEMP;
    const steps = base / TEMP_STEP;
    let nextSteps;
    if (isOnTemperatureGrid(base)) nextSteps = Math.round(steps) + direction;
    else nextSteps = direction > 0 ? Math.ceil(steps) : Math.floor(steps);
    return clamp(Math.round(nextSteps * TEMP_STEP * 10) / 10, MIN_TEMP, MAX_TEMP);
  }

  function currentMinuteStamp() {
    return Math.floor(Date.now() / MS_PER_MINUTE);
  }

  function nowInWeek() {
    const now = new Date();
    return {
      dayIndex: (now.getDay() + 6) % 7, // JS weeks start on Sunday, DAYS on Monday
      minutes: now.getHours() * MINUTES_PER_HOUR + now.getMinutes(),
    };
  }

  const numberFormats = new Map();

  function numberFormat(locale, minFraction) {
    const key = `${locale || ""}|${minFraction}`;
    if (!numberFormats.has(key)) {
      numberFormats.set(
        key,
        new Intl.NumberFormat(locale, { minimumFractionDigits: minFraction, maximumFractionDigits: 1 }),
      );
    }
    return numberFormats.get(key);
  }

  /** Map Home Assistant's number_format setting to an Intl locale. */
  function numberLocale(haLocale) {
    switch (haLocale.number_format) {
      case "comma_decimal":
        return "en-US";
      case "decimal_comma":
        return "de-DE";
      case "space_comma":
        return "fr-FR";
      case "system":
        return undefined;
      default:
        return haLocale.language;
    }
  }

  /** Map Home Assistant's time_format setting to Intl's hour12 option. */
  function hour12Option(haLocale) {
    if (haLocale.time_format === "12") return true;
    if (haLocale.time_format === "24") return false;
    return undefined;
  }

  // ------------------------------------------------------- schedule model

  function normalizeProfiles(profiles) {
    const result = {};
    for (const day of DAYS) {
      const points = (profiles && Array.isArray(profiles[day]) && profiles[day]) || [];
      result[day] = points.map((point) => ({
        time: String(point?.time ?? ""),
        temperature: parseTemperature(point?.temperature),
      }));
    }
    return result;
  }

  /**
   * Websocket request that saves a draft. ``expected_profiles`` is the state
   * the draft started from, so the server refuses the write if the schedule
   * was changed elsewhere (e.g. in the Bosch app) in the meantime.
   */
  function buildUpdateRequest(draft) {
    return {
      type: "bosch_shc_schedule/update",
      room_id: draft.roomId,
      schedule_id: draft.scheduleId,
      profiles: normalizeProfiles(draft.profiles),
      expected_profiles: normalizeProfiles(draft.baseline),
    };
  }

  /** Rooms the overview shows as tiles: only those with heating schedules. */
  function overviewRooms(rooms) {
    return (rooms || []).filter((room) => room && Array.isArray(room.schedules) && room.schedules.length > 0);
  }

  /**
   * Normalize the `extra_climates` option to [{entity, name, note}]. Entries
   * are climate entity ids or objects {entity, name?, note?}; throws on
   * anything else.
   */
  function normalizeExtraClimates(value) {
    if (value === undefined || value === null) return [];
    if (!Array.isArray(value)) throw new Error("'extra_climates' must be a list of climate entity ids");
    return value.map((item, index) => {
      const entry = typeof item === "string" ? { entity: item } : item;
      const position = index + 1;
      if (!entry || typeof entry !== "object" || typeof entry.entity !== "string" || !CLIMATE_ENTITY_ID.test(entry.entity)) {
        throw new Error(`'extra_climates' entry ${position} needs a climate entity id, e.g. climate.hallway`);
      }
      for (const key of ["name", "note"]) {
        if (entry[key] !== undefined && typeof entry[key] !== "string") {
          throw new Error(`'extra_climates' entry ${position}: '${key}' must be a string`);
        }
      }
      return { entity: entry.entity, name: entry.name || null, note: entry.note || null };
    });
  }

  /** Name of the area of an entity (its own area, else its device's), or null. */
  function areaNameOf(hass, entityId) {
    const entity = hass && hass.entities ? hass.entities[entityId] : null;
    if (!entity) return null;
    const device = entity.device_id && hass.devices ? hass.devices[entity.device_id] : null;
    const areaId = entity.area_id || (device && device.area_id) || null;
    const area = areaId && hass.areas ? hass.areas[areaId] : null;
    return (area && area.name) || null;
  }

  /**
   * What a tile for a thermostat outside the controller shows, taken from its
   * Home Assistant state object (undefined if the entity does not exist).
   */
  function climateTileData(entry, stateObj, areaName) {
    const attributes = (stateObj && stateObj.attributes) || {};
    const available = Boolean(stateObj) && !UNAVAILABLE_STATES.includes(stateObj.state);
    return {
      entity: entry.entity,
      name: entry.name || areaName || attributes.friendly_name || entry.entity,
      exists: Boolean(stateObj),
      available,
      current: available ? parseTemperature(attributes.current_temperature) : null,
      target: available ? parseTemperature(attributes.temperature) : null,
      mode: available ? stateObj.state : null,
      note: entry.note,
    };
  }

  /** Schedule a closed tile shows: the active one, else the first. */
  function shownSchedule(room) {
    const schedules = (room && room.schedules) || [];
    return schedules.find((schedule) => schedule.id === room.active_schedule_id) || schedules[0] || null;
  }

  /** Validate and copy the card configuration; throws with a readable message. */
  function validateConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Invalid configuration");
    if (config.room !== undefined && typeof config.room !== "string") {
      throw new Error("'room' must be a room_id string, e.g. hz_1");
    }
    if (config.title !== undefined && typeof config.title !== "string") {
      throw new Error("'title' must be a string");
    }
    if (config.layout !== undefined && !LAYOUTS.includes(config.layout)) {
      throw new Error(`'layout' must be one of: ${LAYOUTS.join(", ")}`);
    }
    normalizeExtraClimates(config.extra_climates);
    const [minWidth, maxWidth] = MIN_TILE_WIDTH_RANGE;
    const tileWidth = config.min_tile_width;
    if (tileWidth !== undefined && (!Number.isInteger(tileWidth) || tileWidth < minWidth || tileWidth > maxWidth)) {
      throw new Error(`'min_tile_width' must be a whole number of pixels from ${minWidth} to ${maxWidth}`);
    }
    return { ...config };
  }

  function clonePoints(points) {
    return points.map((point) => ({ time: point.time, temperature: point.temperature }));
  }

  function timeProblems(point, index, previousMinutes) {
    const params = { n: index + 1, time: point.time };
    const minutes = parseTime(point.time);
    if (minutes === null) return [{ index, field: "time", code: "time", params }];
    const problems = [];
    if (index === 0 && minutes !== 0) problems.push({ index, field: "time", code: "first", params });
    if (minutes % RASTER_MINUTES !== 0) problems.push({ index, field: "time", code: "raster", params });
    if (previousMinutes !== null && minutes <= previousMinutes) {
      problems.push({ index, field: "time", code: "order", params: { ...params, prev: formatTime(previousMinutes) } });
    }
    return problems;
  }

  function temperatureProblems(point, index) {
    const temp = point.temperature;
    const params = { n: index + 1, temp };
    let code = null;
    if (!Number.isFinite(temp)) code = "temp_missing";
    else if (temp < MIN_TEMP || temp > MAX_TEMP) code = "temp_range";
    else if (!isOnTemperatureGrid(temp)) code = "temp_step";
    return code ? [{ index, field: "temperature", code, params }] : [];
  }

  /**
   * Check one day the way the backend does: first point at 00:00, times
   * strictly ascending on the 15-minute raster, temperatures 5-30 °C in 0.5
   * steps. Returns [{index, field, code, params}]; index -1 concerns the day.
   */
  function findDayProblems(points) {
    if (!points || points.length === 0) return [{ index: -1, field: null, code: "empty", params: {} }];
    const problems = [];
    let previousMinutes = null;
    points.forEach((point, index) => {
      problems.push(...timeProblems(point, index, previousMinutes), ...temperatureProblems(point, index));
      const minutes = parseTime(point.time);
      if (minutes !== null) previousMinutes = minutes;
    });
    return problems;
  }

  /** Turn switch points into drawable segments; malformed points are skipped. */
  function toSegments(points) {
    const valid = (points || [])
      .map((point) => ({ start: parseTime(point.time), temperature: point.temperature }))
      .filter((point) => point.start !== null)
      .sort((a, b) => a.start - b.start);
    const segments = [];
    valid.forEach((point, index) => {
      const end = index + 1 < valid.length ? valid[index + 1].start : MINUTES_PER_DAY;
      if (end > point.start) segments.push({ start: point.start, end, temperature: point.temperature });
    });
    return segments;
  }

  /** End of the period that starts at points[index], or null if not determinable. */
  function periodEnd(points, index) {
    const start = parseTime(points[index].time);
    const end = index + 1 < points.length ? parseTime(points[index + 1].time) : MINUTES_PER_DAY;
    return start !== null && end !== null && end > start ? end : null;
  }

  function findLargestGap(points) {
    let largest = null;
    points.forEach((point, index) => {
      const start = parseTime(point.time);
      if (start === null) return;
      const next = points.slice(index + 1).map((item) => parseTime(item.time)).find((m) => m !== null && m > start);
      const end = next ?? MINUTES_PER_DAY;
      if (!largest || end - start > largest.end - largest.start) largest = { index, start, end };
    });
    return largest;
  }

  /** Where a new switch point goes: halfway into the largest gap, on the raster. */
  function findInsertSlot(points) {
    const gap = findLargestGap(points);
    if (!gap) return null;
    const firstOnRaster = Math.ceil(gap.start / RASTER_MINUTES) * RASTER_MINUTES;
    const halfway = firstOnRaster + Math.floor((gap.end - firstOnRaster) / 2 / RASTER_MINUTES) * RASTER_MINUTES;
    const minutes = halfway > gap.start ? halfway : firstOnRaster + RASTER_MINUTES;
    if (minutes <= gap.start || minutes >= gap.end) return null;
    return { index: gap.index + 1, minutes };
  }

  // ----------------------------------------------------------------- colors

  function channelToLinear(channel) {
    const c = channel / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }

  function relativeLuminance(rgb) {
    return 0.2126 * channelToLinear(rgb[0]) + 0.7152 * channelToLinear(rgb[1]) + 0.0722 * channelToLinear(rgb[2]);
  }

  function contrastRatio(rgbA, rgbB) {
    const [high, low] = [relativeLuminance(rgbA), relativeLuminance(rgbB)].sort((a, b) => b - a);
    return (high + 0.05) / (low + 0.05);
  }

  function interpolateTemperatureRgb(temp) {
    if (temp <= TEMP_STOPS[0][0]) return TEMP_STOPS[0][1];
    for (let i = 1; i < TEMP_STOPS.length; i++) {
      const [upperTemp, upperRgb] = TEMP_STOPS[i];
      if (temp <= upperTemp) {
        const [lowerTemp, lowerRgb] = TEMP_STOPS[i - 1];
        const fraction = (temp - lowerTemp) / (upperTemp - lowerTemp);
        return lowerRgb.map((value, k) => Math.round(value + (upperRgb[k] - value) * fraction));
      }
    }
    return TEMP_STOPS[TEMP_STOPS.length - 1][1];
  }

  /** Background for a temperature plus the text color with the better contrast. */
  function temperatureColor(temp) {
    const rgb = Number.isFinite(temp) ? interpolateTemperatureRgb(temp) : UNKNOWN_TEMP_RGB;
    const text = contrastRatio(rgb, DARK_TEXT.rgb) >= contrastRatio(rgb, LIGHT_TEXT.rgb) ? DARK_TEXT : LIGHT_TEXT;
    return { bg: `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`, fg: text.css, rgb, fgRgb: text.rgb };
  }

  // ------------------------------------------------------------------ styles

  const STYLES = `
    :host { display: block; touch-action: manipulation; }
    ha-card {
      display: block;
      background: var(--ha-card-background, var(--card-background-color, #fff));
      color: var(--primary-text-color, #212121);
      border-radius: var(--ha-card-border-radius, 12px);
      box-shadow: var(--ha-card-box-shadow, none);
      border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
      container-type: inline-size;
    }
    .card { padding: 12px 16px 16px; }
    .sr-only {
      position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden;
      clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
    }
    .header { display: flex; align-items: center; gap: 8px; min-height: 36px; }
    .title { flex: 1; min-width: 0; margin: 0; font-size: 1.25em; font-weight: 500; line-height: 1.3; text-wrap: balance; }
    button {
      font: inherit; cursor: pointer; border-radius: 8px; padding: 6px 12px; min-height: 36px;
      border: 1px solid var(--divider-color, #ccc); background: transparent; color: var(--primary-text-color);
      -webkit-tap-highlight-color: transparent;
    }
    button:hover:not(:disabled) { background: var(--secondary-background-color, rgba(127,127,127,0.12)); }
    button:disabled { opacity: 0.45; cursor: default; }
    button.primary {
      background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4);
      color: var(--text-primary-color, #fff); font-weight: 500;
    }
    button.primary:hover:not(:disabled) { background: var(--primary-color, #03a9f4); filter: brightness(1.1); }
    button.danger { color: var(--error-color, #db4437); border-color: var(--error-color, #db4437); }
    button.icon {
      width: 36px; height: 36px; padding: 0; display: inline-flex; align-items: center; justify-content: center;
      border-color: transparent; font-size: 1.15em; line-height: 1; flex: none;
    }
    button.ghost { border-color: transparent; color: var(--primary-color); }
    button:focus-visible, select:focus-visible, input:focus-visible {
      outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px;
    }
    .chip:focus-within { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px; }
    .chip input:focus-visible { outline: none; }
    select, input[type="text"] {
      font: inherit; color: var(--primary-text-color, #212121);
      background-color: var(--secondary-background-color, var(--card-background-color, #fff));
      border: 1px solid var(--divider-color, #ccc); border-radius: 8px;
      min-height: 36px; padding: 4px 8px; box-sizing: border-box; font-variant-numeric: tabular-nums;
    }
    select:disabled { opacity: 0.6; }
    select[aria-invalid="true"], input[aria-invalid="true"] { border-color: var(--error-color, #db4437); }
    .pickers { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 8px; }
    .field { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
    .field > span { font-size: 0.8em; color: var(--secondary-text-color, #727272); }
    .field select { width: 100%; }
    .status { margin-top: 10px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; }
    .badge {
      display: inline-flex; align-items: center; gap: 4px; font-size: 0.8em; font-weight: 500;
      padding: 2px 8px; border-radius: 999px; border: 1px solid var(--divider-color, #ccc);
      color: var(--secondary-text-color, #727272); white-space: nowrap;
    }
    .badge.active { color: var(--success-color, #43a047); border-color: var(--success-color, #43a047); }
    .status .spacer { flex: 1; }
    .info { margin-top: 6px; font-size: 0.9em; color: var(--secondary-text-color, #727272); line-height: 1.5; }
    .info strong { color: var(--primary-text-color); font-weight: 500; font-variant-numeric: tabular-nums; }
    .info .sep { margin: 0 2px; }
    .bar-msg {
      margin-top: 8px; padding: 8px 10px; border-radius: 8px; font-size: 0.9em; line-height: 1.4;
      background: var(--secondary-background-color, rgba(127,127,127,0.1));
      display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    }
    .bar-msg .text { flex: 1 1 180px; min-width: 0; overflow-wrap: anywhere; }
    .bar-msg .actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .bar-msg.warn { border-left: 4px solid var(--warning-color, #ffa600); }
    .bar-msg.error { border-left: 4px solid var(--error-color, #db4437); }
    .bar-msg.success { border-left: 4px solid var(--success-color, #43a047); }
    .bar-msg.info { border-left: 4px solid var(--info-color, var(--primary-color, #03a9f4)); }
    .week { margin-top: 12px; }
    .axis {
      position: relative; height: 22px; margin-left: 30px; font-size: 0.72em;
      color: var(--secondary-text-color, #727272); font-variant-numeric: tabular-nums;
    }
    .axis .lbl { position: absolute; bottom: 8px; transform: translateX(-50%); white-space: nowrap; }
    .axis .lbl.first { transform: none; }
    .axis .lbl.last { transform: translateX(-100%); }
    .axis .lbl.odd { display: none; }
    @container (min-width: 600px) { .axis .lbl.odd { display: block; } }
    .axis .ticks { position: absolute; left: 0; right: 0; bottom: 0; height: 7px; }
    .axis .tk {
      position: absolute; bottom: 0; width: 1px; margin-left: -0.5px;
      background: var(--secondary-text-color, #727272); opacity: 0.35;
    }
    .axis .tk.major { height: 7px; opacity: 0.85; }
    .axis .tk.hour { height: 5px; opacity: 0.6; }
    .axis .tk.half { height: 3px; }
    .axis .tk.quarter { height: 2px; opacity: 0.25; }
    button.day-row {
      display: flex; align-items: center; gap: 6px; width: 100%; min-height: 0; padding: 3px 0;
      border: 0; border-radius: 6px; background: none; text-align: left; color: inherit;
    }
    button.day-row:hover:not(:disabled) { background: none; }
    button.day-row:hover .bar { filter: brightness(1.05); }
    .day-label {
      width: 24px; flex: none; font-size: 0.85em; font-weight: 500;
      color: var(--secondary-text-color, #727272);
    }
    .day-row.today .day-label { color: var(--primary-color, #03a9f4); }
    .day-row.selected .day-label { color: var(--primary-text-color); }
    .bar {
      position: relative; display: block; flex: 1; height: 28px; border-radius: 6px; overflow: hidden;
      background: var(--secondary-background-color, rgba(127,127,127,0.15));
    }
    .day-row.selected .bar { box-shadow: 0 0 0 2px var(--primary-color, #03a9f4); }
    .day-row.invalid .bar { box-shadow: 0 0 0 2px var(--error-color, #db4437); }
    .seg { position: absolute; top: 0; bottom: 0; box-shadow: inset 1px 0 0 rgba(0,0,0,0.18); }
    .seg:first-child { box-shadow: none; }
    /* Labels sit in their own layer above the guide lines and carry the
       segment color, so a line never cuts through the digits. */
    .seg-label {
      position: absolute; top: 0; bottom: 0; z-index: 2; container-type: inline-size;
      display: flex; align-items: center; justify-content: center; overflow: hidden;
    }
    .seg-label span {
      padding: 0 2px; border-radius: 3px;
      font-size: 11px; font-weight: 500; white-space: nowrap; font-variant-numeric: tabular-nums;
    }
    @container (max-width: 25px) { .seg-label span { display: none; } }
    /* Guide lines through every day bar: each hour, stronger every 6 h. */
    .bar .grid {
      position: absolute; inset: 0; z-index: 1; pointer-events: none;
      background-image:
        linear-gradient(to right, rgba(0,0,0,0.38) 0 1px, transparent 1px),
        linear-gradient(to right, rgba(0,0,0,0.13) 0 1px, transparent 1px);
      background-size: calc(100% / 4) 100%, calc(100% / 24) 100%;
      background-repeat: repeat-x;
    }
    .bar .now {
      position: absolute; top: 0; bottom: 0; z-index: 3; width: 2px; margin-left: -1px;
      background: var(--primary-text-color, #212121);
      box-shadow: 0 0 0 1px var(--card-background-color, #fff);
    }
    .bar .empty {
      position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
      font-size: 0.75em; color: var(--secondary-text-color, #727272);
    }
    .editor {
      margin: 4px 0 8px 30px; padding: 8px 10px 10px; border-radius: 8px;
      border: 1px solid var(--divider-color, #ccc);
    }
    .editor button, .editor select, .editor input, .day-row { scroll-margin-bottom: 120px; }
    .editor-head { display: flex; align-items: center; gap: 8px; }
    .editor-head .name { flex: 1; margin: 0; font-size: 1em; font-weight: 500; }
    .points { display: flex; flex-direction: column; gap: 6px; margin-top: 4px; }
    .point { display: flex; align-items: center; gap: 6px; flex-wrap: nowrap; }
    .swatch { width: 8px; height: 28px; border-radius: 3px; flex: none; }
    .time { display: inline-flex; align-items: center; gap: 2px; flex: none; width: 100px; }
    .time select { padding: 4px 2px 4px 6px; flex: 1; min-width: 0; }
    .time .fixed {
      display: inline-block; padding: 0 8px; line-height: 36px;
      color: var(--secondary-text-color, #727272); font-variant-numeric: tabular-nums;
    }
    .temp { display: inline-flex; align-items: center; gap: 2px; flex: none; }
    .temp input { width: 60px; text-align: right; padding: 4px 6px; }
    .temp .unit { font-size: 0.85em; color: var(--secondary-text-color, #727272); margin-left: 2px; }
    .temp button.icon { width: 32px; height: 32px; min-height: 32px; border-color: var(--divider-color, #ccc); }
    .point .grow { flex: 1; min-width: 0; }
    .point .until { font-size: 0.8em; color: var(--secondary-text-color, #727272); white-space: nowrap; }
    .point button.delete { color: var(--error-color, #db4437); }
    .point .icon-spacer { width: 36px; flex: none; }
    .point.read-only { gap: 10px; font-variant-numeric: tabular-nums; }
    .point.read-only .start { min-width: 44px; }
    .errors { margin: 8px 0 0; padding: 0 0 0 18px; color: var(--error-color, #db4437); font-size: 0.85em; line-height: 1.4; }
    .editor .add { margin-top: 8px; }
    .note { font-size: 0.8em; color: var(--secondary-text-color, #727272); margin-top: 6px; }
    .copy {
      min-width: 0; margin: 10px 0 0; padding: 8px 0 0; border: 0;
      border-top: 1px solid var(--divider-color, #ccc);
    }
    .copy .label {
      float: left; width: 100%; padding: 0; margin-bottom: 6px;
      font-size: 0.85em; color: var(--secondary-text-color, #727272);
    }
    .chips { clear: both; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .chip {
      display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px;
      border: 1px solid var(--divider-color, #ccc); font-size: 0.85em; cursor: pointer; user-select: none;
      min-height: 32px; box-sizing: border-box;
    }
    .chip:hover { background: var(--secondary-background-color, rgba(127,127,127,0.12)); }
    .chip input { margin: 0; accent-color: var(--primary-color, #03a9f4); }
    .copy .actions { display: flex; gap: 8px; margin-top: 8px; }
    .footer {
      position: sticky; bottom: 0; z-index: 1; margin: 12px -16px -16px; padding: 10px 16px 12px;
      background: var(--ha-card-background, var(--card-background-color, #fff));
      border-top: 1px solid var(--divider-color, #ccc);
      border-radius: 0 0 var(--ha-card-border-radius, 12px) var(--ha-card-border-radius, 12px);
    }
    .footer .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .footer .unsaved { flex: 1 1 140px; font-weight: 500; color: var(--warning-color, #ffa600); }
    .footer .actions { display: flex; gap: 8px; }
    .footer .errors { margin-bottom: 8px; }
    .loading { padding: 16px 0; color: var(--secondary-text-color, #727272); }
    /* Overview: the outer card steps back, every room is a tile of its own. */
    ha-card.overview { background: none; border: 0; box-shadow: none; border-radius: 0; }
    ha-card.overview > .card { padding: 0; }
    /* align-items: start - an open tile grows downward without stretching its row neighbours. */
    .tiles {
      display: grid; gap: var(--bsc-gap, 12px); margin-top: 8px; align-items: start;
      grid-template-columns: repeat(auto-fill, minmax(min(var(--bsc-tile-min, 360px), 100%), 1fr));
    }
    .tile {
      min-width: 0; padding: 12px; container-type: inline-size; box-sizing: border-box;
      background: var(--ha-card-background, var(--card-background-color, #fff));
      border-radius: var(--ha-card-border-radius, 12px);
      border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
      box-shadow: var(--ha-card-box-shadow, none);
    }
    .tile.expanded { border-color: var(--primary-color, #03a9f4); box-shadow: 0 0 0 1px var(--primary-color, #03a9f4); }
    .tile-head { display: flex; align-items: center; gap: 8px; min-height: 36px; }
    .tile-title {
      flex: 1; min-width: 0; margin: 0; font-size: 1.1em; font-weight: 500; line-height: 1.3;
      overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    }
    .tile.expanded .tile-title { white-space: normal; overflow-wrap: anywhere; }
    .tile-head button { flex: none; }
    .tile-head button .glyph { display: block; }
    button.icon.tinted { color: var(--primary-color, #03a9f4); }
    button.icon.tinted.thermostat { color: var(--state-climate-heat-color, #ff8100); }
    .tile .info { margin-top: 2px; min-height: 3em; } /* two lines, keeps closed tiles level */
    .tile .info .item { white-space: nowrap; }
    .tile .week { margin-top: 8px; }
    .tile .footer {
      margin: 12px -12px -12px; padding: 10px 12px 12px;
      border-radius: 0 0 var(--ha-card-border-radius, 12px) var(--ha-card-border-radius, 12px);
    }
    .tile .pickers { grid-template-columns: minmax(0, 1fr); }
    div.day-row { display: flex; align-items: center; gap: 6px; padding: 3px 0; cursor: pointer; }
    div.day-row:hover .bar { filter: brightness(1.05); }
    .climate-tile { cursor: pointer; }
    .climate-tile .note { margin-top: 6px; }
    @container (max-width: 480px) {
      .point .until { display: none; }
    }
    @container (max-width: 420px) {
      .card { padding: 10px 12px 12px; }
      .footer { margin: 12px -12px -12px; padding: 10px 12px 12px; }
      .editor { margin-left: 0; padding: 8px; }
      .point { gap: 4px; }
      .temp input { width: 52px; }
    }
  `;

  // ------------------------------------------------------- event dispatch

  // Click and change handlers by data-action; `this` is the card.
  const CLICK_HANDLERS = {
    "open-day"(el) { this._toggleDay(el.dataset.day); },
    "close-day"() { this._closeDay(); },
    "add-point"() { this._addPoint(); },
    "delete-point"(el) { this._deletePoint(Number(el.dataset.index)); },
    "temp-dec"(el) { this._stepPointTemperature(Number(el.dataset.index), -1); },
    "temp-inc"(el) { this._stepPointTemperature(Number(el.dataset.index), 1); },
    "copy-all"() { this._toggleAllCopyTargets(); },
    "copy"() { this._copyDay(); },
    "save"() { this._save(); },
    "discard"() { this._askDiscard(); },
    "discard-yes"() { this._discard(); },
    "discard-no"() { this._cancelDiscard(); },
    "activate"() { this._askActivate(); },
    "activate-yes"() { this._activate(); },
    "activate-no"() { this._cancelActivate(); },
    "switch-yes"() { this._confirmSwitch(); },
    "switch-no"() { this._cancelSwitch(); },
    "reload"() { this._loadRooms(); },
    "open-tile"(el) { this._requestOpenTile(el.dataset.room, el.dataset.day || null); },
    "close-tile"() { this._requestCloseTile(); },
    "more-info"(el) { this._openMoreInfo(el.dataset.entity); },
    "dismiss"() { this._dismissNotice(); },
  };

  const CHANGE_HANDLERS = {
    "select-room"(el) { this._requestSelect(el.value, null, "select-room"); },
    "select-schedule"(el) { this._requestSelect(this._roomId, el.value, "select-schedule"); },
    "hour"(el) { this._setPointTime(Number(el.dataset.index), "hour", el.value); },
    "minute"(el) { this._setPointTime(Number(el.dataset.index), "minute", el.value); },
    "temperature"(el) { this._setPointTemperature(Number(el.dataset.index), el.value); },
    "copy-target"(el) { this._setCopyTarget(el.dataset.day, el.checked); },
  };

  // -------------------------------------------------------------------- card

  class BoschScheduleCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._config = {};
      this._hass = null;
      this._isAdmin = false;
      this._lang = "en";
      this._haLocale = { language: "en" };
      this._localeKey = "";

      this._rooms = null; // null until the first successful load
      this._loading = false;
      this._loadError = null;
      this._lastFetch = 0;

      this._roomId = null;
      this._scheduleId = null;
      this._tileOpen = false; // overview: the tile of _roomId is open for editing
      this._extraClimates = []; // overview: [{entity, name, note}] from extra_climates
      this._extraStates = []; // their state objects at the last render check
      this._draft = null; // {roomId, scheduleId, profiles} while editing
      this._editDay = null;
      this._copyTargets = new Set();

      // {roomId, scheduleId, source, open, day} waiting for "discard changes?";
      // `open` (overview only) is the tile state after switching.
      this._pendingSelect = null;
      this._confirmActivate = false;
      this._confirmDiscard = false;
      this._busy = null; // "save" | "activate" | null
      this._notice = null; // {kind, text, area}
      this._noticeTimer = null;

      this._content = null;
      this._liveRegion = null;
      this._announcedNotice = null;
      this._pendingFocus = null;
      this._renderTimer = null;
      this._renderedMinute = -1;

      this._onVisibilityChange = () => {
        if (document.visibilityState === "visible") this._refreshIfStale();
      };
      this._onBeforeUnload = (ev) => {
        if (!this._isDirty()) return;
        ev.preventDefault();
        ev.returnValue = ""; // required by some browsers to show the prompt
      };
      this.shadowRoot.addEventListener("click", (ev) => this._dispatch(CLICK_HANDLERS, ev));
      this.shadowRoot.addEventListener("change", (ev) => this._dispatch(CHANGE_HANDLERS, ev));
    }

    // ---- Lovelace API

    static getStubConfig() {
      return {};
    }

    setConfig(config) {
      const validated = validateConfig(config);
      const roomChanged = validated.room !== this._config.room;
      this._config = validated;
      this._extraClimates = normalizeExtraClimates(validated.extra_climates);
      this._extraStates = [];
      if (!this._isOverview() && roomChanged && validated.room && !this._isDirty() && this._findRoom(validated.room)) {
        this._applySelect(validated.room, null);
      }
      this._scheduleRender();
    }

    set hass(hass) {
      const isFirst = !this._hass;
      this._hass = hass;
      const userOrLocaleChanged = this._applyUserAndLocale(hass);
      const extraChanged = this._extraClimatesChanged(hass);
      if (this._rooms === null && !this._loading && !this._loadError && hass) this._loadRooms();
      if (isFirst || userOrLocaleChanged || extraChanged || this._nowMarkerIsStale()) this._scheduleRender();
    }

    get hass() {
      return this._hass;
    }

    getCardSize() {
      return this._isOverview() ? 16 : 8;
    }

    getGridOptions() {
      return { columns: 12, min_columns: this._isOverview() ? 12 : 6 };
    }

    connectedCallback() {
      document.addEventListener("visibilitychange", this._onVisibilityChange);
      window.addEventListener("beforeunload", this._onBeforeUnload);
      if (this._hass && this._rooms !== null) this._refreshIfStale();
      this._scheduleRender();
    }

    disconnectedCallback() {
      document.removeEventListener("visibilitychange", this._onVisibilityChange);
      window.removeEventListener("beforeunload", this._onBeforeUnload);
    }

    _isOverview() {
      return this._config.layout === LAYOUT_OVERVIEW;
    }

    /** Cheap check in the hass setter: did the state of an extra thermostat change? */
    _extraClimatesChanged(hass) {
      if (!this._isOverview() || !this._extraClimates.length) return false;
      const states = this._extraClimates.map((entry) => (hass && hass.states ? hass.states[entry.entity] : undefined));
      const changed =
        states.length !== this._extraStates.length || states.some((state, index) => state !== this._extraStates[index]);
      this._extraStates = states;
      return changed;
    }

    _openMoreInfo(entityId) {
      if (!entityId) return;
      this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
    }

    // ---- user, language and formatting

    get _strings() {
      return STRINGS[this._lang] || STRINGS.en;
    }

    /** Take admin flag and locale from hass; returns true if anything changed. */
    _applyUserAndLocale(hass) {
      const isAdmin = Boolean(hass && hass.user && hass.user.is_admin);
      const haLocale = { language: (hass && hass.language) || "en", ...((hass && hass.locale) || {}) };
      const localeKey = [haLocale.language, haLocale.number_format, haLocale.time_format].join("|");
      const changed = isAdmin !== this._isAdmin || localeKey !== this._localeKey;
      this._isAdmin = isAdmin;
      this._haLocale = haLocale;
      this._localeKey = localeKey;
      this._lang = pickLanguage(haLocale.language);
      if (!isAdmin) this._confirmActivate = false;
      return changed;
    }

    _nowMarkerIsStale() {
      // Never re-render under the user's hands just to move the marker.
      return currentMinuteStamp() !== this._renderedMinute && !this.shadowRoot.activeElement;
    }

    _formatTemp(temp, minFraction = 0) {
      if (!Number.isFinite(temp)) return "–";
      return numberFormat(numberLocale(this._haLocale), minFraction).format(temp);
    }

    _formatNextChangeTime(value) {
      if (value === null || value === undefined || value === "") return "";
      const text = String(value);
      if (/^\d{1,2}:\d{2}$/.test(text)) return text;
      const date = new Date(text);
      if (Number.isNaN(date.getTime())) return text;
      const isToday = date.toDateString() === new Date().toDateString();
      return new Intl.DateTimeFormat(this._haLocale.language, {
        weekday: isToday ? undefined : "short",
        hour: "2-digit",
        minute: "2-digit",
        hour12: hour12Option(this._haLocale),
      }).format(date);
    }

    _problemText(problem) {
      const params = { ...problem.params };
      if (params.temp !== undefined) params.temp = this._formatTemp(params.temp);
      return fillTemplate(this._strings[`err_${problem.code}`], params);
    }

    // ---- data loading

    _refreshIfStale() {
      if (!this._hass || this._loading || this._busy) return;
      if (Date.now() - this._lastFetch < REFRESH_MIN_INTERVAL_MS) return;
      this._loadRooms();
    }

    async _loadRooms() {
      if (!this._hass || this._loading) return;
      this._loading = true;
      this._loadError = null;
      this._scheduleRender();
      try {
        const rooms = await this._hass.callWS({ type: "bosch_shc_schedule/rooms" });
        if (!Array.isArray(rooms)) throw new Error("unexpected response");
        this._rooms = rooms;
        this._ensureSelection();
      } catch (err) {
        if (this._rooms === null) this._loadError = errorMessage(err);
        else this._setNotice("error", fillTemplate(this._strings.load_error, { msg: errorMessage(err) }), "top");
      } finally {
        this._loading = false;
        this._lastFetch = Date.now();
        this._scheduleRender();
      }
    }

    _replaceRoom(room) {
      if (!room || typeof room !== "object" || !room.room_id) {
        this._loadRooms(); // unexpected response shape: fall back to a full reload
        return;
      }
      const rooms = (this._rooms || []).filter((item) => item.room_id !== room.room_id);
      const index = (this._rooms || []).findIndex((item) => item.room_id === room.room_id);
      rooms.splice(index >= 0 ? index : rooms.length, 0, room);
      this._rooms = rooms;
      this._lastFetch = Date.now();
      this._ensureSelection();
    }

    // ---- selection

    _findRoom(roomId) {
      return (this._rooms || []).find((room) => room.room_id === roomId) || null;
    }

    _room() {
      return this._findRoom(this._roomId);
    }

    _schedule() {
      const room = this._room();
      return (room && (room.schedules || []).find((schedule) => schedule.id === this._scheduleId)) || null;
    }

    /** Display name; the controller's SYSTEM plan is the app's "predefined" one. */
    _scheduleName(schedule) {
      const name = schedule && schedule.name ? schedule.name : this._strings.unnamed;
      return schedule && schedule.type === SYSTEM_SCHEDULE_TYPE ? `${name} (${this._strings.predefined})` : name;
    }

    _ensureSelection() {
      this._selectExistingRoom();
      this._selectExistingSchedule();
      this._dropStaleDraft();
    }

    _selectExistingRoom() {
      if (this._room()) return;
      this._tileOpen = false;
      const rooms = this._rooms || [];
      const preferred = this._findRoom(this._config.room) || rooms[0] || null;
      this._roomId = preferred ? preferred.room_id : null;
      this._scheduleId = null;
    }

    _selectExistingSchedule() {
      if (this._schedule()) return;
      const room = this._room();
      const schedules = (room && room.schedules) || [];
      const preferred = schedules.find((schedule) => schedule.id === room.active_schedule_id) || schedules[0];
      this._scheduleId = preferred ? preferred.id : null;
    }

    _dropStaleDraft() {
      if (this._draft && !this._hasDraft()) {
        this._draft = null;
        this._editDay = null;
      }
    }

    _requestSelect(roomId, scheduleId, source) {
      if (roomId === this._roomId && (scheduleId === null || scheduleId === this._scheduleId)) return;
      if (this._isDirty()) {
        this._pendingSelect = { roomId, scheduleId, source };
        this._clearNotice();
        this._pendingFocus = ["switch-yes"];
        return;
      }
      this._applySelect(roomId, scheduleId);
    }

    _confirmSwitch() {
      const pending = this._pendingSelect;
      if (!pending) return;
      this._applySelect(pending.roomId, pending.scheduleId);
      if (pending.open === undefined) {
        this._pendingFocus = [pending.source];
        return;
      }
      this._setTileOpen(pending.open, pending.day);
    }

    _cancelSwitch() {
      if (this._pendingSelect) this._pendingFocus = [this._pendingSelect.source];
      this._pendingSelect = null;
    }

    _applySelect(roomId, scheduleId) {
      this._roomId = roomId;
      this._scheduleId = scheduleId;
      this._draft = null;
      this._editDay = null;
      this._copyTargets.clear();
      this._pendingSelect = null;
      this._confirmActivate = false;
      this._confirmDiscard = false;
      this._clearNotice();
      this._ensureSelection();
    }

    // ---- overview tiles

    /** Open the tile of `roomId` (optionally with `day`); asks first if there are unsaved changes. */
    _requestOpenTile(roomId, day) {
      if (this._busy || !this._findRoom(roomId)) return;
      if (this._tileOpen && roomId === this._roomId) {
        if (day) this._editDay = day;
        return;
      }
      if (this._isDirty()) {
        this._askBeforeLeaving({ roomId, scheduleId: null, source: `open-${roomId}`, open: true, day });
        return;
      }
      this._applySelect(roomId, null);
      this._setTileOpen(true, day);
    }

    /** Close the open tile; asks first if there are unsaved changes. */
    _requestCloseTile() {
      if (!this._tileOpen) return;
      const target = { roomId: this._roomId, scheduleId: this._scheduleId, source: "close-tile", open: false };
      if (this._isDirty()) {
        this._askBeforeLeaving(target);
        return;
      }
      this._applySelect(target.roomId, target.scheduleId);
      this._setTileOpen(false);
    }

    _askBeforeLeaving(pending) {
      this._pendingSelect = pending;
      this._clearNotice();
      this._pendingFocus = ["switch-yes"];
    }

    _setTileOpen(open, day = null) {
      this._tileOpen = open;
      this._editDay = open && day ? day : null;
      this._pendingFocus = open ? [day ? `day-${day}` : "select-schedule", "close-tile"] : [`open-${this._roomId}`];
    }

    // ---- draft state

    _hasDraft() {
      return Boolean(
        this._draft && this._draft.roomId === this._roomId && this._draft.scheduleId === this._scheduleId,
      );
    }

    _serverProfiles() {
      const schedule = this._schedule();
      return normalizeProfiles(schedule && schedule.profiles);
    }

    /** Profiles shown: the draft while editing, otherwise the server state. */
    _viewedProfiles() {
      return this._hasDraft() ? this._draft.profiles : this._serverProfiles();
    }

    _isDirty() {
      return this._hasDraft() && JSON.stringify(this._draft.profiles) !== JSON.stringify(this._serverProfiles());
    }

    _canEdit() {
      const schedule = this._schedule();
      return this._isAdmin && Boolean(schedule) && schedule.type !== SYSTEM_SCHEDULE_TYPE;
    }

    _isActive() {
      const room = this._room();
      return Boolean(room && this._scheduleId && room.active_schedule_id === this._scheduleId);
    }

    /** Start a draft from the server state if there is none; returns its profiles. */
    _ensureDraft() {
      if (!this._hasDraft()) {
        this._draft = {
          roomId: this._roomId,
          scheduleId: this._scheduleId,
          profiles: this._serverProfiles(),
          baseline: this._serverProfiles(),
        };
      }
      return this._draft.profiles;
    }

    /** Switch points of the open day for editing, or null if editing is not allowed. */
    _editablePoints() {
      if (!this._canEdit() || !this._editDay) return null;
      return this._ensureDraft()[this._editDay];
    }

    _editablePoint(index) {
      const points = this._editablePoints();
      return points ? points[index] || null : null;
    }

    _firstDraftProblem() {
      for (const day of DAYS) {
        const problems = findDayProblems(this._draft.profiles[day]);
        if (problems.length) return { day, problem: problems[0] };
      }
      return null;
    }

    // ---- notices

    _setNotice(kind, text, area) {
      clearTimeout(this._noticeTimer);
      this._notice = { kind, text, area };
      if (kind !== "success") return;
      const notice = this._notice;
      this._noticeTimer = setTimeout(() => {
        if (this._notice !== notice) return;
        this._notice = null;
        this._scheduleRender();
      }, SUCCESS_NOTICE_MS);
    }

    _clearNotice() {
      clearTimeout(this._noticeTimer);
      this._notice = null;
    }

    _dismissNotice() {
      const area = this._notice && this._notice.area;
      this._clearNotice();
      this._pendingFocus = area === "editor" ? ["add-point", "close-day"] : ["select-schedule", "reload"];
    }

    // ---- day editor

    _toggleDay(day) {
      this._editDay = this._editDay === day ? null : day;
      this._copyTargets.clear();
      if (this._notice && this._notice.area === "editor") this._clearNotice();
    }

    _closeDay() {
      this._pendingFocus = [`day-${this._editDay}`];
      this._editDay = null;
    }

    _addPoint() {
      const points = this._editablePoints();
      if (!points) return;
      if (points.length === 0) {
        points.push({ time: formatTime(0), temperature: DEFAULT_TEMP });
        return;
      }
      const slot = findInsertSlot(points);
      if (!slot) {
        this._setNotice("error", this._strings.no_room_for_point, "editor");
        return;
      }
      const inherited = points[slot.index - 1].temperature;
      const temperature = Number.isFinite(inherited) ? inherited : DEFAULT_TEMP;
      points.splice(slot.index, 0, { time: formatTime(slot.minutes), temperature });
      this._pendingFocus = [`hour-${slot.index}`];
    }

    _deletePoint(index) {
      const points = this._editablePoints();
      if (!points || index <= 0) return; // the 00:00 point cannot be deleted
      points.splice(index, 1);
      this._pendingFocus = [`del-${index}`, `del-${index - 1}`, "add-point"];
    }

    _setPointTime(index, part, value) {
      const point = this._editablePoint(index);
      if (!point || index === 0) return;
      const current = parseTime(point.time) ?? 0;
      let hours = Math.floor(current / MINUTES_PER_HOUR);
      let minutes = current % MINUTES_PER_HOUR;
      if (part === "hour") hours = Number(value);
      else minutes = Number(value);
      point.time = formatTime(hours * MINUTES_PER_HOUR + minutes);
    }

    _setPointTemperature(index, value) {
      const point = this._editablePoint(index);
      if (point) point.temperature = parseTemperature(value);
    }

    _stepPointTemperature(index, direction) {
      const point = this._editablePoint(index);
      if (point) point.temperature = stepTemperature(point.temperature, direction);
    }

    _copyTargetsOtherThanOpenDay() {
      return DAYS.filter((day) => day !== this._editDay);
    }

    _allCopyTargetsSelected() {
      return this._copyTargetsOtherThanOpenDay().every((day) => this._copyTargets.has(day));
    }

    _setCopyTarget(day, selected) {
      if (selected) this._copyTargets.add(day);
      else this._copyTargets.delete(day);
    }

    _toggleAllCopyTargets() {
      const selectAll = !this._allCopyTargetsSelected();
      this._copyTargets.clear();
      if (selectAll) this._copyTargetsOtherThanOpenDay().forEach((day) => this._copyTargets.add(day));
    }

    _copyDay() {
      const strings = this._strings;
      const source = this._editablePoints();
      if (!source) return;
      if (findDayProblems(source).length) {
        this._setNotice("error", strings.copy_invalid, "editor");
        return;
      }
      const targets = this._copyTargetsOtherThanOpenDay().filter((day) => this._copyTargets.has(day));
      if (!targets.length) {
        this._setNotice("error", strings.copy_none, "editor");
        return;
      }
      const profiles = this._ensureDraft();
      for (const day of targets) profiles[day] = clonePoints(source);
      this._copyTargets.clear();
      const names = targets.map((day) => strings.days_short[DAYS.indexOf(day)]).join(", ");
      this._setNotice("success", fillTemplate(strings.copied, { days: names }), "editor");
    }

    // ---- save, discard, activate

    async _save() {
      if (!this._isDirty() || this._busy || !this._canEdit()) return;
      const firstProblem = this._firstDraftProblem();
      if (firstProblem) {
        this._revealProblem(firstProblem);
        return;
      }
      const request = buildUpdateRequest(this._draft);
      await this._runBusy("save", async () => {
        try {
          const room = await this._hass.callWS(request);
          if (this._roomId === request.room_id && this._scheduleId === request.schedule_id) this._draft = null;
          this._replaceRoom(room);
          this._setNotice("success", this._strings.saved, "bottom");
          this._pendingFocus = [`day-${this._editDay}`, "select-schedule"];
        } catch (err) {
          this._setNotice("error", fillTemplate(this._strings.save_error, { msg: errorMessage(err) }), "bottom");
          this._pendingFocus = ["save"];
        }
      });
    }

    /** Open the day of the first problem and move focus to the offending field. */
    _revealProblem({ day, problem }) {
      this._editDay = day;
      this._setNotice("error", this._strings.save_invalid, "bottom");
      const keys = [];
      if (problem.field === "temperature") keys.push(`temp-${problem.index}`);
      if (problem.field === "time" && problem.index > 0) keys.push(`hour-${problem.index}`);
      this._pendingFocus = [...keys, `day-${day}`];
    }

    _askDiscard() {
      this._confirmDiscard = true;
      this._pendingFocus = ["discard-yes"];
    }

    _cancelDiscard() {
      this._confirmDiscard = false;
      this._pendingFocus = ["discard"];
    }

    _discard() {
      this._draft = null;
      this._confirmDiscard = false;
      this._copyTargets.clear();
      this._clearNotice();
      this._pendingFocus = [`day-${this._editDay}`, "select-schedule"];
    }

    _askActivate() {
      if (this._isDirty()) {
        this._setNotice("error", this._strings.activate_dirty, "top");
        return;
      }
      this._confirmActivate = true;
      this._pendingFocus = ["activate-yes"];
    }

    _cancelActivate() {
      this._confirmActivate = false;
      this._pendingFocus = ["activate"];
    }

    async _activate() {
      const schedule = this._schedule();
      if (!this._isAdmin || this._busy || this._isDirty() || !schedule) return;
      const request = { type: "bosch_shc_schedule/activate", room_id: this._roomId, schedule_id: schedule.id };
      const name = this._scheduleName(schedule);
      await this._runBusy("activate", async () => {
        try {
          this._replaceRoom(await this._hass.callWS(request));
          this._setNotice("success", fillTemplate(this._strings.activated, { schedule: name }), "top");
          this._pendingFocus = ["select-schedule"];
        } catch (err) {
          this._setNotice("error", fillTemplate(this._strings.activate_error, { msg: errorMessage(err) }), "top");
          this._pendingFocus = ["activate"];
        } finally {
          this._confirmActivate = false;
        }
      });
    }

    async _runBusy(kind, task) {
      this._busy = kind;
      this._clearNotice();
      this._scheduleRender();
      try {
        await task();
      } finally {
        this._busy = null;
        this._scheduleRender();
      }
    }

    // ---- events

    _dispatch(handlers, ev) {
      const el = ev.target.closest("[data-action]");
      if (!el || el.disabled) return;
      const handler = handlers[el.dataset.action];
      if (!handler) return;
      handler.call(this, el);
      this._scheduleRender();
    }

    // ---- rendering: DOM update and focus

    _scheduleRender() {
      if (this._renderTimer) return;
      // Deferred so that focus moves (e.g. Tab after a change event) complete
      // before the DOM is replaced; focus is then restored by data-focus key.
      this._renderTimer = setTimeout(() => {
        this._renderTimer = null;
        this._render();
      }, 0);
    }

    _render() {
      this._ensureSkeleton();
      const requestedFocus = this._pendingFocus || [];
      this._pendingFocus = null;
      const active = this.shadowRoot.activeElement;
      const keptFocus = active && active.dataset ? active.dataset.focus : null;
      this._renderedMinute = currentMinuteStamp();
      this._haCard.classList.toggle("overview", this._isOverview());
      this._content.innerHTML = this._renderContent();
      // A requested focus move may scroll; keeping the current focus must not.
      if (!this._focusFirst(requestedFocus, false) && keptFocus) this._focusFirst([keptFocus], true);
      this._announceNotice();
    }

    /** Static shell rendered once; only `.card` is replaced, the live region persists. */
    _ensureSkeleton() {
      if (this._content) return;
      this.shadowRoot.innerHTML = `<style>${STYLES}</style><ha-card><div class="card"></div></ha-card><div
        class="sr-only" aria-live="polite" aria-atomic="true"></div>`;
      this._content = this.shadowRoot.querySelector(".card");
      this._haCard = this.shadowRoot.querySelector("ha-card");
      this._liveRegion = this.shadowRoot.querySelector("[aria-live]");
    }

    /** Focus the first enabled element matching one of the data-focus keys. */
    _focusFirst(keys, preventScroll) {
      for (const key of keys) {
        const el = this._content.querySelector(`[data-focus="${CSS.escape(key)}"]`);
        if (el && !el.disabled) {
          el.focus({ preventScroll });
          return true;
        }
      }
      return false;
    }

    _announceNotice() {
      if (this._notice === this._announcedNotice) return;
      this._announcedNotice = this._notice;
      this._liveRegion.textContent = this._notice ? this._notice.text : "";
    }

    // ---- rendering: markup

    _renderContent() {
      const header = this._renderHeader();
      const loadState = this._renderLoadState();
      if (loadState !== null) return header + loadState;
      if (this._isOverview()) return header + this._renderOverview();
      return header + this._renderPickers() + this._renderSwitchConfirm() + this._renderInfo() + this._renderRoomBody();
    }

    _renderRoomBody() {
      const schedule = this._schedule();
      return schedule
        ? this._renderScheduleView(schedule)
        : renderMessage("info", escapeHtml(this._strings.no_schedules)) + this._renderNotice("top");
    }

    // ---- rendering: overview

    _renderOverview() {
      const strings = this._strings;
      const rooms = overviewRooms(this._rooms);
      const openRoomId = this._tileOpen ? this._roomId : null;
      const minWidth = this._config.min_tile_width || DEFAULT_MIN_TILE_WIDTH;
      const notice = openRoomId ? "" : this._renderNotice("top");
      const roomTiles = rooms
        .map((room) => (room.room_id === openRoomId ? this._renderOpenTile(room) : this._renderClosedTile(room)))
        .join("");
      const climateTiles = this._extraClimates.map((entry) => this._renderClimateTile(entry)).join("");
      const empty = rooms.length || this._extraClimates.length ? "" : renderMessage("info", escapeHtml(strings.no_rooms));
      return `${notice}${empty}<div class="tiles" style="--bsc-tile-min:${Number(minWidth)}px">${roomTiles}${climateTiles}</div>`;
    }

    /** Plain tile for a thermostat outside the controller: values only, its schedule lives elsewhere. */
    _renderClimateTile(entry) {
      const strings = this._strings;
      const stateObj = this._hass && this._hass.states ? this._hass.states[entry.entity] : undefined;
      const data = climateTileData(entry, stateObj, areaNameOf(this._hass, entry.entity));
      const titleId = `climate-title-${entry.entity}`;
      const items = [];
      if (!data.available) {
        items.push([strings.status, data.exists ? strings.unavailable : `${strings.entity_missing} (${entry.entity})`]);
      } else {
        if (Number.isFinite(data.current)) items.push([strings.current_temp, `${this._formatTemp(data.current, 1)}${DEGREE}`]);
        if (Number.isFinite(data.target)) items.push([strings.setpoint_temp, `${this._formatTemp(data.target, 1)}${DEGREE}`]);
        const modeText = this._hass && this._hass.formatEntityState ? this._hass.formatEntityState(stateObj) : data.mode;
        items.push([strings.mode, modeText]);
      }
      const info = items
        .map(([label, value]) => `<span class="item">${escapeHtml(label)}: <strong>${escapeHtml(value)}</strong></span>`)
        .join(` <span class="sep" aria-hidden="true">·</span> `);
      const details = renderButton({
        action: "more-info",
        focusKey: `more-info-${entry.entity}`,
        labelHtml: `${decorativeIcon("›")} ${escapeHtml(strings.details)}`,
        ariaLabel: fillTemplate(strings.details_label, { name: data.name }),
        disabled: !data.exists,
        data: { entity: entry.entity },
      });
      // The whole tile opens the details for pointer users; keyboard uses the button.
      const tileAction = data.exists ? ` data-action="more-info" data-entity="${escapeHtml(entry.entity)}"` : "";
      return `
        <section class="tile climate-tile${data.available ? "" : " unavailable"}" aria-labelledby="${escapeHtml(titleId)}"${tileAction}>
          <div class="tile-head">
            <h3 class="tile-title" id="${escapeHtml(titleId)}" title="${escapeHtml(data.name)}">${escapeHtml(data.name)}</h3>
            ${details}
          </div>
          <div class="info">${info}</div>
          <div class="note">${escapeHtml(data.note || strings.external_schedule)}</div>
        </section>`;
    }

    _renderClosedTile(room) {
      const strings = this._strings;
      const name = room.name || room.room_id;
      const titleId = `tile-title-${room.room_id}`;
      const open = renderButton({
        action: "open-tile",
        focusKey: `open-${room.room_id}`,
        labelHtml: this._isAdmin ? EDIT_ICON : VIEW_ICON,
        className: "icon tinted",
        ariaLabel: fillTemplate(this._isAdmin ? strings.edit_room_label : strings.view_room_label, { room: name }),
        disabled: Boolean(this._busy),
        data: { room: room.room_id },
      });
      const schedule = shownSchedule(room);
      return `
        <section class="tile" aria-labelledby="${escapeHtml(titleId)}">
          <div class="tile-head">
            <h3 class="tile-title" id="${escapeHtml(titleId)}" title="${escapeHtml(name)}">${escapeHtml(name)}</h3>
            ${this._renderThermostatButton(room)}
            ${open}
          </div>
          ${this._renderInfo(room)}
          ${this._renderTileWeek(room, schedule)}
        </section>`;
    }

    _renderOpenTile(room) {
      const strings = this._strings;
      const name = room.name || room.room_id;
      const titleId = `tile-title-${room.room_id}`;
      const close = renderButton({
        action: "close-tile",
        labelHtml: CLOSE_ICON,
        className: "icon tinted",
        ariaLabel: fillTemplate(strings.close_room_label, { room: name }),
        disabled: Boolean(this._busy),
      });
      return `
        <section class="tile expanded" aria-labelledby="${escapeHtml(titleId)}">
          <div class="tile-head">
            <h3 class="tile-title" id="${escapeHtml(titleId)}">${escapeHtml(name)}</h3>
            ${this._renderThermostatButton(room)}
            ${close}
          </div>
          ${this._renderSwitchConfirm()}
          ${this._renderInfo(room)}
          ${this._renderSchedulePicker()}
          ${this._renderRoomBody()}
        </section>`;
    }

    /** Icon button opening the room's thermostat; empty if the backend links none HA knows. */
    _renderThermostatButton(room) {
      const entityId = thermostatEntityId(room, this._hass);
      if (!entityId) return "";
      return renderButton({
        action: "more-info",
        focusKey: `thermostat-${room.room_id}`,
        labelHtml: THERMOSTAT_ICON,
        className: "icon tinted thermostat",
        ariaLabel: fillTemplate(this._strings.thermostat_label, { room: room.name || room.room_id }),
        data: { entity: entityId },
      });
    }

    /** Read-only week of a closed tile; tapping a day opens the tile on that day. */
    _renderTileWeek(room, schedule) {
      const profiles = normalizeProfiles(schedule && schedule.profiles);
      const now = nowInWeek();
      const rows = DAYS.map((day, dayIndex) => {
        const points = profiles[day];
        const nowMinutes = dayIndex === now.dayIndex ? now.minutes : null;
        const classes = ["day-row", nowMinutes !== null && "today"].filter(Boolean).join(" ");
        // Pointer shortcut only; keyboard and screen readers use the tile's button.
        return `
          <div class="${classes}" data-action="open-tile" data-room="${escapeHtml(room.room_id)}" data-day="${day}">
            <span class="day-label" aria-hidden="true">${escapeHtml(this._strings.days_short[dayIndex])}</span>
            <span class="sr-only">${escapeHtml(this._daySummary(dayIndex, points, false))}</span>
            <span class="bar" aria-hidden="true">${this._renderBar(points, nowMinutes)}</span>
          </div>`;
      });
      return `<div class="week">${renderAxis(OVERVIEW_TICK_MINUTES)}${rows.join("")}</div>`;
    }

    _renderHeader() {
      const strings = this._strings;
      const title = this._config.title !== undefined ? this._config.title : strings.title;
      return `
        <div class="header">
          <h2 class="title">${escapeHtml(title)}</h2>
          ${renderButton({
            action: "reload",
            labelHtml: decorativeIcon("⟳"),
            className: "icon",
            ariaLabel: strings.refresh,
            disabled: this._loading || Boolean(this._busy),
          })}
        </div>`;
    }

    /** Loading, error and empty states; null once rooms are there to show. */
    _renderLoadState() {
      const strings = this._strings;
      if (!this._hass || (this._rooms === null && !this._loadError)) {
        return `<div class="loading">${escapeHtml(strings.loading)}</div>`;
      }
      if (this._rooms === null) {
        const retry = renderButton({ action: "reload", focusKey: "retry", labelHtml: escapeHtml(strings.retry) });
        return renderMessage("error", escapeHtml(fillTemplate(strings.load_error, { msg: this._loadError })), retry);
      }
      if (this._rooms.length === 0) return renderMessage("info", escapeHtml(strings.no_rooms));
      return null;
    }

    _renderPickers() {
      const strings = this._strings;
      const disabled = this._busy ? " disabled" : "";
      const roomOptions = this._rooms
        .map((item) => this._renderOption(item.room_id, item.name || item.room_id, item.room_id === this._roomId))
        .join("");
      return `
        <div class="pickers">
          <label class="field"><span>${escapeHtml(strings.room)}</span>
            <select name="room" data-action="select-room" data-focus="select-room"${disabled}>${roomOptions}</select>
          </label>
          ${this._renderScheduleField()}
        </div>`;
    }

    _renderSchedulePicker() {
      return `<div class="pickers">${this._renderScheduleField()}</div>`;
    }

    _renderScheduleField() {
      const room = this._room();
      const scheduleOptions = ((room && room.schedules) || [])
        .map((item) => this._renderOption(item.id, this._scheduleLabel(room, item), item.id === this._scheduleId))
        .join("");
      const disabled = this._busy || !scheduleOptions ? " disabled" : "";
      return `
        <label class="field"><span>${escapeHtml(this._strings.schedule)}</span>
          <select name="schedule" data-action="select-schedule" data-focus="select-schedule"${disabled}>${scheduleOptions}</select>
        </label>`;
    }

    _renderOption(value, label, selected) {
      return `<option value="${escapeHtml(value)}"${selected ? " selected" : ""}>${escapeHtml(label)}</option>`;
    }

    _scheduleLabel(room, schedule) {
      const strings = this._strings;
      let label = this._scheduleName(schedule);
      if (room.active_schedule_id === schedule.id) label += ` — ${strings.active}`;
      return label;
    }

    _renderSwitchConfirm() {
      if (!this._pendingSelect) return "";
      const strings = this._strings;
      const text = fillTemplate(strings.switch_confirm, { schedule: this._scheduleName(this._schedule()) });
      const yesLabel = this._pendingSelect.open === false ? strings.close_yes : strings.switch_yes;
      const actions =
        renderButton({ action: "switch-yes", className: "danger", labelHtml: escapeHtml(yesLabel) }) +
        renderButton({ action: "switch-no", labelHtml: escapeHtml(strings.cancel) });
      return renderMessage("warn", escapeHtml(text), actions);
    }

    _renderInfo(room = this._room()) {
      if (!room) return "";
      const strings = this._strings;
      const active = (room.schedules || []).find((item) => item.id === room.active_schedule_id);
      const activeName = active ? this._scheduleName(active) : strings.no_active_schedule;
      const items = [[strings.active_schedule, activeName]];
      // Optional fields: shown only when the backend sends them.
      const current = parseTemperature(room.current_temperature);
      const setpoint = parseTemperature(room.setpoint_temperature);
      if (Number.isFinite(current)) items.push([strings.current_temp, `${this._formatTemp(current, 1)}${DEGREE}`]);
      if (Number.isFinite(setpoint)) items.push([strings.setpoint_temp, `${this._formatTemp(setpoint, 1)}${DEGREE}`]);
      const nextChange = this._nextChangeText(room.next_change);
      if (nextChange) items.push([strings.next_change, nextChange]);
      const html = items
        .map(([label, value]) => `<span class="item">${escapeHtml(label)}: <strong>${escapeHtml(value)}</strong></span>`)
        .join(` <span class="sep" aria-hidden="true">·</span> `); // spaces: line breaks between items
      return `<div class="info">${html}</div>`;
    }

    _nextChangeText(nextChange) {
      if (!nextChange) return "";
      const temp = parseTemperature(nextChange.temperature);
      const parts = [this._formatNextChangeTime(nextChange.time)];
      if (Number.isFinite(temp)) parts.push(`${this._formatTemp(temp, 1)}${DEGREE}`);
      return parts.filter(Boolean).join(" → ");
    }

    _renderScheduleView(schedule) {
      return [
        this._renderStatus(schedule),
        this._renderActivateConfirm(schedule),
        this._renderReadOnlyNote(schedule),
        this._renderNotice("top"),
        this._renderWeek(),
        this._renderFooter(),
        this._isDirty() ? "" : this._renderNotice("bottom"),
      ].join("");
    }

    _renderStatus(schedule) {
      const strings = this._strings;
      const isActive = this._isActive();
      const badges = [
        isActive
          ? `<span class="badge active">${decorativeIcon("●")}${escapeHtml(strings.badge_active)}</span>`
          : `<span class="badge">${escapeHtml(strings.badge_inactive)}</span>`,
      ];
      if (schedule.type === SYSTEM_SCHEDULE_TYPE) badges.push(`<span class="badge">${escapeHtml(strings.badge_system)}</span>`);
      if (!this._canEdit()) badges.push(`<span class="badge">${escapeHtml(strings.badge_read_only)}</span>`);
      const showActivate = this._isAdmin && !isActive && !this._confirmActivate;
      const activate = showActivate
        ? renderButton({
            action: "activate",
            className: "primary",
            labelHtml: escapeHtml(strings.activate),
            disabled: Boolean(this._busy),
          })
        : "";
      return `<div class="status">${badges.join("")}<span class="spacer"></span>${activate}</div>`;
    }

    _renderActivateConfirm(schedule) {
      if (!this._isAdmin || this._isActive() || !this._confirmActivate) return "";
      const strings = this._strings;
      const room = this._room();
      const busy = Boolean(this._busy);
      const text = fillTemplate(strings.activate_confirm, {
        schedule: this._scheduleName(schedule),
        room: room.name || room.room_id,
      });
      const yesLabel = this._busy === "activate" ? strings.activating : strings.activate_yes;
      const actions =
        renderButton({ action: "activate-yes", className: "primary", labelHtml: escapeHtml(yesLabel), disabled: busy }) +
        renderButton({ action: "activate-no", labelHtml: escapeHtml(strings.cancel), disabled: busy });
      return renderMessage("warn", escapeHtml(text), actions);
    }

    _renderReadOnlyNote(schedule) {
      const strings = this._strings;
      if (!this._isAdmin) return `<div class="note">${escapeHtml(strings.read_only_user)}</div>`;
      if (schedule.type === SYSTEM_SCHEDULE_TYPE) return `<div class="note">${escapeHtml(strings.read_only_system)}</div>`;
      return "";
    }

    _renderNotice(area) {
      const notice = this._notice;
      if (!notice || notice.area !== area) return "";
      const dismiss = renderButton({
        action: "dismiss",
        className: "icon",
        labelHtml: decorativeIcon("×"),
        ariaLabel: this._strings.close,
      });
      return renderMessage(escapeHtml(notice.kind), escapeHtml(notice.text), dismiss);
    }

    // ---- rendering: week view

    _renderWeek() {
      const profiles = this._viewedProfiles();
      const now = nowInWeek();
      const rows = DAYS.map((day, dayIndex) => {
        const nowMinutes = dayIndex === now.dayIndex ? now.minutes : null;
        const editor = this._editDay === day ? this._renderEditor(day, dayIndex, profiles[day] || []) : "";
        return this._renderDayRow(day, dayIndex, profiles[day] || [], nowMinutes) + editor;
      });
      return `<div class="week">${renderAxis(EDITOR_TICK_MINUTES)}${rows.join("")}</div>`;
    }

    _renderDayRow(day, dayIndex, points, nowMinutes) {
      const selected = this._editDay === day;
      const invalid = this._hasDraft() && findDayProblems(points).length > 0;
      const classes = ["day-row", selected && "selected", invalid && "invalid", nowMinutes !== null && "today"];
      return `
        <button type="button" class="${classes.filter(Boolean).join(" ")}" data-action="open-day" data-day="${day}"
          data-focus="day-${day}" aria-expanded="${selected}" aria-controls="editor-${day}">
          <span class="day-label" aria-hidden="true">${escapeHtml(this._strings.days_short[dayIndex])}</span>
          <span class="sr-only">${escapeHtml(this._daySummary(dayIndex, points, invalid))}</span>
          <span class="bar" aria-hidden="true">${this._renderBar(points, nowMinutes)}</span>
        </button>`;
    }

    /** Text equivalent of a day bar for screen readers. */
    _daySummary(dayIndex, points, invalid) {
      const strings = this._strings;
      const periods = points.map((point) => `${point.time} ${this._formatTemp(point.temperature)}${DEGREE}`);
      const parts = [strings.days_long[dayIndex], periods.join(", ") || strings.no_data];
      if (invalid) parts.push(strings.day_has_errors);
      return parts.join(": ");
    }

    _renderBar(points, nowMinutes) {
      const segments = toSegments(points);
      let html = segments.length ? "" : `<span class="empty">${escapeHtml(this._strings.no_data)}</span>`;
      const parts = segments.map((segment) => this._renderSegment(segment));
      html += parts.map((part) => part.fill).join("");
      html += `<span class="grid"></span>`;
      html += parts.map((part) => part.label).join("");
      if (nowMinutes !== null) html += `<span class="now" style="left:${(nowMinutes / MINUTES_PER_DAY) * 100}%"></span>`;
      return html;
    }

    _renderSegment(segment) {
      const color = temperatureColor(segment.temperature);
      const left = (segment.start / MINUTES_PER_DAY) * 100;
      const width = ((segment.end - segment.start) / MINUTES_PER_DAY) * 100;
      const temp = this._formatTemp(segment.temperature);
      const tooltip = `${formatTime(segment.start)}–${formatTime(segment.end)} · ${temp}${DEGREE}`;
      const box = `left:${left}%;width:${width}%`;
      return {
        fill: `<span class="seg" style="${box};background:${color.bg}"></span>`,
        label: `<span class="seg-label" style="${box}" title="${escapeHtml(tooltip)}"><span
          style="background:${color.bg};color:${color.fg}">${escapeHtml(temp)}</span></span>`,
      };
    }

    // ---- rendering: day editor

    _renderEditor(day, dayIndex, points) {
      const strings = this._strings;
      const dayName = strings.days_long[dayIndex];
      const close = renderButton({
        action: "close-day",
        className: "icon",
        labelHtml: decorativeIcon("×"),
        ariaLabel: fillTemplate(strings.close_day, { day: dayName }),
      });
      const body = this._canEdit() ? this._renderEditableDay(points) : this._renderReadOnlyDay(points);
      return `
        <div class="editor" id="editor-${day}" role="region" aria-labelledby="editor-title-${day}">
          <div class="editor-head"><h3 class="name" id="editor-title-${day}">${escapeHtml(dayName)}</h3>${close}</div>
          ${body}
          ${this._renderNotice("editor")}
        </div>`;
    }

    _renderReadOnlyDay(points) {
      if (!points.length) return `<div class="note">${escapeHtml(this._strings.no_data)}</div>`;
      const rows = points.map((point, index) => {
        const color = temperatureColor(point.temperature);
        return `
          <div class="point read-only">
            <span class="swatch" style="background:${color.bg}"></span>
            <span class="start">${escapeHtml(point.time)}</span>
            <span>${escapeHtml(`${this._formatTemp(point.temperature, 1)}${DEGREE}`)}</span>
            <span class="until">${escapeHtml(this._untilText(points, index))}</span>
          </div>`;
      });
      return `<div class="points">${rows.join("")}</div>`;
    }

    _renderEditableDay(points) {
      const problems = this._hasDraft() ? findDayProblems(points) : [];
      const rows = points.map((point, index) => this._renderEditablePoint(points, index, problems));
      const list = rows.length ? rows.join("") : `<div class="note">${escapeHtml(this._strings.no_data)}</div>`;
      const add = renderButton({
        action: "add-point",
        className: "ghost add",
        labelHtml: `${decorativeIcon("+")} ${escapeHtml(this._strings.add_point)}`,
        disabled: Boolean(this._busy),
      });
      const messages = problems.map((problem) => this._problemText(problem));
      return `<div class="points">${list}</div>${renderErrorList(messages)}${add}${this._renderCopySection()}`;
    }

    _untilText(points, index) {
      const end = periodEnd(points, index);
      if (end === null) return "";
      return fillTemplate(this._strings.until, { time: end === MINUTES_PER_DAY ? "24:00" : formatTime(end) });
    }

    _renderEditablePoint(points, index, problems) {
      const point = points[index];
      const own = problems.filter((problem) => problem.index === index);
      const timeInvalid = own.some((problem) => problem.field === "time");
      const temperatureInvalid = own.some((problem) => problem.field === "temperature");
      const color = temperatureColor(point.temperature);
      return `
        <div class="point">
          <span class="swatch" style="background:${color.bg}"></span>
          <span class="time">${index === 0 ? this._renderFixedTime(point) : this._renderTimeSelects(point, index, timeInvalid)}</span>
          ${this._renderTemperatureControl(point, index, temperatureInvalid)}
          ${index === 0 ? `<span class="icon-spacer"></span>` : this._renderDeleteButton(index)}
          <span class="grow"><span class="until">${escapeHtml(this._untilText(points, index))}</span></span>
        </div>`;
    }

    _renderFixedTime(point) {
      return `<span class="fixed" title="${escapeHtml(this._strings.first_fixed)}">${escapeHtml(point.time)} ${decorativeIcon(
        "🔒",
      )}<span class="sr-only">${escapeHtml(this._strings.first_fixed)}</span></span>`;
    }

    _renderTimeSelects(point, index, invalid) {
      const strings = this._strings;
      const n = index + 1;
      const minutes = parseTime(point.time);
      const hour = minutes === null ? null : Math.floor(minutes / MINUTES_PER_HOUR);
      const minute = minutes === null ? null : minutes % MINUTES_PER_HOUR;
      const hours = Array.from({ length: HOURS_PER_DAY }, (_, h) => h);
      const minuteChoices =
        minute === null || MINUTE_CHOICES.includes(minute)
          ? MINUTE_CHOICES
          : [...MINUTE_CHOICES, minute].sort((a, b) => a - b); // show off-raster data as it is
      const hourSelect = this._renderNumberSelect({
        part: "hour",
        index,
        values: hours,
        selected: hour,
        label: fillTemplate(strings.hour_n, { n }),
        invalid,
      });
      const minuteSelect = this._renderNumberSelect({
        part: "minute",
        index,
        values: minuteChoices,
        selected: minute,
        label: fillTemplate(strings.minute_n, { n }),
        invalid,
      });
      return `${hourSelect}<span aria-hidden="true">:</span>${minuteSelect}`;
    }

    _renderNumberSelect({ part, index, values, selected, label, invalid }) {
      const placeholder = selected === null ? `<option value="" selected disabled>--</option>` : "";
      const options = values
        .map((value) => this._renderOption(value, String(value).padStart(2, "0"), value === selected))
        .join("");
      return `<select name="${part}-${index}" data-action="${part}" data-index="${index}" data-focus="${part}-${index}"
        aria-label="${escapeHtml(label)}" aria-invalid="${invalid}"${this._busy ? " disabled" : ""}>${placeholder}${options}</select>`;
    }

    _renderTemperatureControl(point, index, invalid) {
      const strings = this._strings;
      const n = index + 1;
      const disabled = Boolean(this._busy);
      // Text input (not type=number) so the decimal separator follows the
      // card's number format instead of the browser locale; parsing accepts both.
      const value = Number.isFinite(point.temperature) ? this._formatTemp(point.temperature, 1) : "";
      const stepButton = (action, symbol, labelKey) =>
        renderButton({
          action,
          focusKey: `${action === "temp-dec" ? "dec" : "inc"}-${index}`,
          className: "icon",
          labelHtml: decorativeIcon(symbol),
          ariaLabel: fillTemplate(strings[labelKey], { n }),
          disabled,
          data: { index },
        });
      return `
        <span class="temp">
          ${stepButton("temp-dec", "−", "decrease_n")}
          <input type="text" name="temperature-${index}" inputmode="decimal" autocomplete="off" spellcheck="false"
            enterkeyhint="done" value="${escapeHtml(value)}" data-action="temperature" data-index="${index}"
            data-focus="temp-${index}" aria-label="${escapeHtml(fillTemplate(strings.temperature_n, { n }))}"
            aria-invalid="${invalid}"${disabled ? " disabled" : ""}>
          ${stepButton("temp-inc", "+", "increase_n")}
          <span class="unit" aria-hidden="true">°C</span>
        </span>`;
    }

    _renderDeleteButton(index) {
      return renderButton({
        action: "delete-point",
        focusKey: `del-${index}`,
        className: "icon delete",
        labelHtml: decorativeIcon("🗑"),
        ariaLabel: fillTemplate(this._strings.delete_n, { n: index + 1 }),
        disabled: Boolean(this._busy),
        data: { index },
      });
    }

    _renderCopySection() {
      const strings = this._strings;
      const disabled = this._busy ? " disabled" : "";
      const chips = this._copyTargetsOtherThanOpenDay()
        .map((target) => {
          const checked = this._copyTargets.has(target) ? " checked" : "";
          const label = strings.days_short[DAYS.indexOf(target)];
          return `<label class="chip"><input type="checkbox" name="copy-${target}" data-action="copy-target"
            data-day="${target}" data-focus="copy-${target}"${checked}${disabled}>${escapeHtml(label)}</label>`;
        })
        .join("");
      const toggleLabel = this._allCopyTargetsSelected() ? strings.copy_none_btn : strings.copy_all;
      const actions =
        renderButton({ action: "copy-all", labelHtml: escapeHtml(toggleLabel), disabled: Boolean(this._busy) }) +
        renderButton({ action: "copy", labelHtml: escapeHtml(strings.copy_btn), disabled: Boolean(this._busy) });
      return `
        <fieldset class="copy">
          <legend class="label">${escapeHtml(strings.copy_to)}</legend>
          <div class="chips">${chips}</div>
          <div class="actions">${actions}</div>
        </fieldset>`;
    }

    // ---- rendering: footer

    _renderFooter() {
      if (!this._isDirty()) return "";
      const strings = this._strings;
      const messages = [];
      DAYS.forEach((day, index) => {
        for (const problem of findDayProblems(this._draft.profiles[day])) {
          messages.push(`${strings.days_short[index]}: ${this._problemText(problem)}`);
        }
      });
      const controls = this._confirmDiscard ? this._renderDiscardConfirm() : this._renderSaveRow();
      return `<div class="footer">${renderErrorList(messages)}${controls}${this._renderNotice("bottom")}</div>`;
    }

    _renderSaveRow() {
      const strings = this._strings;
      const busy = Boolean(this._busy);
      const saveLabel = this._busy === "save" ? strings.saving : strings.save;
      return `
        <div class="row">
          <span class="unsaved">${decorativeIcon("●")} ${escapeHtml(strings.unsaved)}</span>
          <span class="actions">
            ${renderButton({ action: "discard", labelHtml: escapeHtml(strings.discard), disabled: busy })}
            ${renderButton({ action: "save", className: "primary", labelHtml: escapeHtml(saveLabel), disabled: busy })}
          </span>
        </div>`;
    }

    _renderDiscardConfirm() {
      const strings = this._strings;
      const actions =
        renderButton({ action: "discard-yes", className: "danger", labelHtml: escapeHtml(strings.discard_yes) }) +
        renderButton({ action: "discard-no", labelHtml: escapeHtml(strings.cancel) });
      return renderMessage("warn", escapeHtml(strings.discard_confirm), actions);
    }
  }

  // Pure helpers, exposed for the unit tests in dev/.
  BoschScheduleCard.helpers = Object.freeze({
    parseTime,
    formatTime,
    parseTemperature,
    isOnTemperatureGrid,
    stepTemperature,
    normalizeProfiles,
    buildUpdateRequest,
    findDayProblems,
    toSegments,
    periodEnd,
    tickLevel,
    axisTicks,
    axisLabels,
    overviewRooms,
    normalizeExtraClimates,
    thermostatEntityId,
    areaNameOf,
    climateTileData,
    shownSchedule,
    validateConfig,
    findInsertSlot,
    temperatureColor,
    contrastRatio,
    numberLocale,
  });

  /** Define the card in whatever registry is global right now, once. */
  function defineCard() {
    const registry = window.customElements;
    if (!registry.get(CARD_TYPE)) registry.define(CARD_TYPE, BoschScheduleCard);
  }

  /**
   * Home Assistant replaces window.customElements with a scoped custom element
   * registry polyfill while its app bundle starts. This file is imported in
   * parallel and may run first; a define at that moment only reaches the
   * native registry, HA's registry never learns the card, and HA shows
   * "Custom element doesn't exist". So on an HA page wait until HA's root
   * element is defined (its registry is in place by then) before defining.
   */
  function defineCardWhenRegistryReady() {
    const isHomeAssistantPage = Boolean(document.querySelector && document.querySelector("home-assistant"));
    if (!isHomeAssistantPage) {
      defineCard();
      return;
    }
    window.customElements.whenDefined("home-assistant").then(defineCard);
  }

  function announceCard() {
    const documentLanguage = pickLanguage(
      (document.documentElement && document.documentElement.lang) || (navigator && navigator.language),
    );
    window.customCards = window.customCards || [];
    if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
      window.customCards.push({
        type: CARD_TYPE,
        name: STRINGS[documentLanguage].card_name,
        description: STRINGS[documentLanguage].card_description,
        preview: false,
        documentationURL: DOCUMENTATION_URL,
      });
    }
    console.info(`%c BOSCH-SCHEDULE-CARD %c ${CARD_VERSION} `, "background:#ea0016;color:#fff", "");
  }

  defineCardWhenRegistryReady();
  announceCard();
})();
