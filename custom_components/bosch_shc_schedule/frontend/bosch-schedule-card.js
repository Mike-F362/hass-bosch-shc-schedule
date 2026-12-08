/*
 * bosch-schedule-card
 *
 * Lovelace card to view and edit the heating schedules of a Bosch Smart Home
 * Controller through the websocket API of the bosch_shc_schedule integration.
 *
 * Single file, no build step, no external imports. Served by the integration.
 *
 * Websocket commands used:
 *   bosch_shc_schedule/rooms                                  -> [room]
 *   bosch_shc_schedule/update   {room_id, schedule_id, profiles} -> room (admin)
 *   bosch_shc_schedule/activate {room_id, schedule_id}          -> room (admin)
 *
 * room = {room_id, name, active_schedule_id, has_free_slots,
 *         next_change: {time, temperature} | null,
 *         schedules: [{id, name, type, profiles: {MONDAY: [{time, temperature}], ...}}]}
 */
(() => {
  "use strict";

  const CARD_TYPE = "bosch-schedule-card";
  const CARD_VERSION = "0.1.0";

  const DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"];
  const MINUTES_PER_DAY = 1440;
  const RASTER_MINUTES = 15;
  const MIN_TEMP = 5;
  const MAX_TEMP = 30;
  const TEMP_STEP = 0.5;
  const DEFAULT_TEMP = 20;
  const REFRESH_MIN_INTERVAL_MS = 10000;
  const SUCCESS_NOTICE_MS = 4000;

  const STRINGS = {
    en: {
      title: "Heating schedules",
      room: "Room",
      schedule: "Schedule",
      active: "active",
      badge_active: "Active",
      badge_inactive: "Inactive",
      badge_system: "System",
      badge_read_only: "Read-only",
      active_schedule: "Active schedule",
      no_active_schedule: "none",
      next_change: "Next change",
      unnamed: "(unnamed)",
      loading: "Loading schedules…",
      refresh: "Reload",
      retry: "Retry",
      load_error: "Could not load schedules: {msg}",
      no_rooms: "No rooms with heating schedules found.",
      no_schedules: "This room has no heating schedules.",
      read_only_user: "Read-only: only administrators can edit and activate schedules.",
      read_only_system: "System schedule – read-only.",
      activate: "Activate",
      activate_confirm: "Activate schedule “{schedule}” for {room} now?",
      activate_yes: "Yes, activate",
      activating: "Activating…",
      activate_dirty: "Save or discard your changes before activating.",
      activated: "Schedule “{schedule}” is now active.",
      activate_error: "Activation failed: {msg}",
      cancel: "Cancel",
      hint_edit: "Tap a day to edit it.",
      hint_view: "Tap a day to see its switch points.",
      close: "Close",
      time: "Time",
      temperature: "Temperature",
      hour: "Hour",
      minute: "Minute",
      add_point: "Add switch point",
      delete_point: "Delete switch point {n}",
      decrease: "Decrease temperature",
      increase: "Increase temperature",
      no_room_for_point: "No free 15-minute slot left on this day.",
      first_fixed: "The first switch point is fixed at 00:00.",
      until: "until {time}",
      copy_to: "Copy this day to",
      copy_all: "All",
      copy_none_btn: "None",
      copy_btn: "Copy",
      copied: "Copied to {days}. Not saved yet.",
      copy_none: "Select at least one day.",
      copy_invalid: "Fix the errors of this day before copying it.",
      unsaved: "Unsaved changes",
      save: "Save",
      saving: "Saving…",
      discard: "Discard",
      saved: "Schedule saved.",
      save_invalid: "Cannot save: fix the errors listed above.",
      save_error: "Saving failed: {msg}",
      switch_confirm: "Discard the unsaved changes to “{schedule}”?",
      switch_yes: "Discard and switch",
      no_data: "no data",
      err_empty: "The day has no switch points.",
      err_first: "The first switch point must be at 00:00.",
      err_time: "Switch point {n}: invalid time.",
      err_raster: "Switch point {n}: {time} is not on the 15-minute raster.",
      err_order: "Switch point {n}: {time} must be later than {prev}.",
      err_temp_missing: "Switch point {n}: temperature is missing or not a number.",
      err_temp_range: "Switch point {n}: {temp} °C is outside 5–30 °C.",
      err_temp_step: "Switch point {n}: {temp} °C is not a multiple of 0.5 °C.",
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
      badge_system: "System",
      badge_read_only: "Nur lesen",
      active_schedule: "Aktiver Plan",
      no_active_schedule: "keiner",
      next_change: "Nächster Wechsel",
      unnamed: "(ohne Name)",
      loading: "Heizpläne werden geladen …",
      refresh: "Neu laden",
      retry: "Erneut versuchen",
      load_error: "Heizpläne konnten nicht geladen werden: {msg}",
      no_rooms: "Keine Räume mit Heizplänen gefunden.",
      no_schedules: "Dieser Raum hat keine Heizpläne.",
      read_only_user: "Nur lesen: Nur Administratoren können Pläne bearbeiten und aktivieren.",
      read_only_system: "Systemplan – nur lesen.",
      activate: "Aktivieren",
      activate_confirm: "Plan „{schedule}“ jetzt für {room} aktivieren?",
      activate_yes: "Ja, aktivieren",
      activating: "Wird aktiviert …",
      activate_dirty: "Vor dem Aktivieren speichern oder verwerfen.",
      activated: "Plan „{schedule}“ ist jetzt aktiv.",
      activate_error: "Aktivieren fehlgeschlagen: {msg}",
      cancel: "Abbrechen",
      hint_edit: "Tippe auf einen Tag, um ihn zu bearbeiten.",
      hint_view: "Tippe auf einen Tag, um seine Schaltpunkte zu sehen.",
      close: "Schließen",
      time: "Zeit",
      temperature: "Temperatur",
      hour: "Stunde",
      minute: "Minute",
      add_point: "Schaltpunkt hinzufügen",
      delete_point: "Schaltpunkt {n} löschen",
      decrease: "Temperatur senken",
      increase: "Temperatur erhöhen",
      no_room_for_point: "An diesem Tag ist kein 15-Minuten-Platz mehr frei.",
      first_fixed: "Der erste Schaltpunkt liegt fest auf 00:00.",
      until: "bis {time}",
      copy_to: "Diesen Tag kopieren nach",
      copy_all: "Alle",
      copy_none_btn: "Keine",
      copy_btn: "Kopieren",
      copied: "Nach {days} kopiert. Noch nicht gespeichert.",
      copy_none: "Mindestens einen Tag auswählen.",
      copy_invalid: "Erst die Fehler dieses Tages beheben, dann kopieren.",
      unsaved: "Ungespeicherte Änderungen",
      save: "Speichern",
      saving: "Wird gespeichert …",
      discard: "Verwerfen",
      saved: "Plan gespeichert.",
      save_invalid: "Speichern nicht möglich: Bitte die Fehler oben beheben.",
      save_error: "Speichern fehlgeschlagen: {msg}",
      switch_confirm: "Ungespeicherte Änderungen an „{schedule}“ verwerfen?",
      switch_yes: "Verwerfen und wechseln",
      no_data: "keine Daten",
      err_empty: "Der Tag hat keine Schaltpunkte.",
      err_first: "Der erste Schaltpunkt muss auf 00:00 liegen.",
      err_time: "Schaltpunkt {n}: ungültige Zeit.",
      err_raster: "Schaltpunkt {n}: {time} liegt nicht im 15-Minuten-Raster.",
      err_order: "Schaltpunkt {n}: {time} muss später als {prev} sein.",
      err_temp_missing: "Schaltpunkt {n}: Temperatur fehlt oder ist keine Zahl.",
      err_temp_range: "Schaltpunkt {n}: {temp} °C liegt außerhalb von 5–30 °C.",
      err_temp_step: "Schaltpunkt {n}: {temp} °C ist kein Vielfaches von 0,5 °C.",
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
    [12, [33, 150, 243]],
    [16, [0, 172, 193]],
    [18, [124, 179, 66]],
    [20, [255, 193, 7]],
    [22, [255, 138, 0]],
    [24, [244, 67, 54]],
    [30, [183, 28, 28]],
  ];

  // ---------------------------------------------------------------- helpers

  function pickLang(code) {
    return String(code || "").toLowerCase().startsWith("de") ? "de" : "en";
  }

  function format(template, params) {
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

  /** Parse "HH:MM" into minutes after midnight, or null when malformed. */
  function parseTime(value) {
    const match = /^(\d{1,2}):(\d{2})$/.exec(String(value ?? ""));
    if (!match) return null;
    const hours = Number(match[1]);
    const minutes = Number(match[2]);
    if (hours > 23 || minutes > 59) return null;
    return hours * 60 + minutes;
  }

  function formatTime(minutes) {
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return `${String(hours).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
  }

  function toTemp(value) {
    if (value === null || value === undefined || value === "") return null;
    const number = typeof value === "number" ? value : Number(String(value).replace(",", "."));
    return Number.isFinite(number) ? number : null;
  }

  function normalizeProfiles(profiles) {
    const result = {};
    for (const day of DAYS) {
      const points = (profiles && Array.isArray(profiles[day]) && profiles[day]) || [];
      result[day] = points.map((point) => ({
        time: String(point?.time ?? ""),
        temperature: toTemp(point?.temperature),
      }));
    }
    return result;
  }

  function clonePoints(points) {
    return points.map((point) => ({ time: point.time, temperature: point.temperature }));
  }

  function channelToLinear(channel) {
    const c = channel / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }

  function luminance(rgb) {
    return 0.2126 * channelToLinear(rgb[0]) + 0.7152 * channelToLinear(rgb[1]) + 0.0722 * channelToLinear(rgb[2]);
  }

  function tempColor(temp) {
    if (!Number.isFinite(temp)) return { bg: "#9e9e9e", fg: "#111111" };
    let rgb = TEMP_STOPS[TEMP_STOPS.length - 1][1];
    if (temp <= TEMP_STOPS[0][0]) {
      rgb = TEMP_STOPS[0][1];
    } else {
      for (let i = 1; i < TEMP_STOPS.length; i++) {
        const [t1, c1] = TEMP_STOPS[i];
        if (temp <= t1) {
          const [t0, c0] = TEMP_STOPS[i - 1];
          const f = (temp - t0) / (t1 - t0);
          rgb = c0.map((v, k) => Math.round(v + (c1[k] - v) * f));
          break;
        }
      }
    }
    const lum = luminance(rgb);
    // Contrast ratio against near-black vs. white; take the better one.
    const darkContrast = (lum + 0.05) / (0.0056 + 0.05);
    const lightContrast = 1.05 / (lum + 0.05);
    return {
      bg: `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`,
      fg: darkContrast >= lightContrast ? "#111111" : "#ffffff",
    };
  }

  /**
   * Validate one day the way the backend does: first point at 00:00, times
   * strictly ascending on the 15-minute raster, temperatures 5-30 °C in 0.5 steps.
   */
  function validateDay(points, s, fmtTemp) {
    const errors = [];
    if (!points || points.length === 0) {
      errors.push(s.err_empty);
      return errors;
    }
    let previous = null;
    points.forEach((point, index) => {
      const n = index + 1;
      const minutes = parseTime(point.time);
      if (minutes === null) {
        errors.push(format(s.err_time, { n }));
      } else {
        if (index === 0 && minutes !== 0) errors.push(s.err_first);
        if (minutes % RASTER_MINUTES !== 0) {
          errors.push(format(s.err_raster, { n, time: point.time }));
        }
        if (previous !== null && minutes <= previous) {
          errors.push(format(s.err_order, { n, time: point.time, prev: formatTime(previous) }));
        }
        previous = minutes;
      }
      const temp = point.temperature;
      if (!Number.isFinite(temp)) {
        errors.push(format(s.err_temp_missing, { n }));
      } else if (temp < MIN_TEMP || temp > MAX_TEMP) {
        errors.push(format(s.err_temp_range, { n, temp: fmtTemp(temp) }));
      } else if (Math.abs(temp / TEMP_STEP - Math.round(temp / TEMP_STEP)) > 1e-9) {
        errors.push(format(s.err_temp_step, { n, temp: fmtTemp(temp) }));
      }
    });
    return errors;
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

  function errorMessage(err) {
    if (!err) return "?";
    if (typeof err === "string") return err;
    return err.message || err.code || err.error || JSON.stringify(err);
  }

  // ------------------------------------------------------------------ styles

  const STYLES = `
    :host { display: block; }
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
    .header { display: flex; align-items: center; gap: 8px; min-height: 36px; }
    .title { flex: 1; font-size: 1.25em; font-weight: 500; line-height: 1.3; }
    button {
      font: inherit; cursor: pointer; border-radius: 8px; padding: 6px 12px;
      border: 1px solid var(--divider-color, #ccc);
      background: transparent; color: var(--primary-text-color);
      min-height: 36px;
    }
    button:disabled { opacity: 0.45; cursor: default; }
    button.primary {
      background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4);
      color: var(--text-primary-color, #fff); font-weight: 500;
    }
    button.danger { color: var(--error-color, #db4437); border-color: var(--error-color, #db4437); }
    button.icon {
      width: 36px; height: 36px; padding: 0; display: inline-flex; align-items: center; justify-content: center;
      border-color: transparent; font-size: 1.15em; line-height: 1; flex: none;
    }
    button.icon:hover:not(:disabled), button.ghost:hover:not(:disabled) {
      background: var(--secondary-background-color, rgba(127,127,127,0.12));
    }
    button.ghost { border-color: transparent; color: var(--primary-color); }
    button:focus-visible, select:focus-visible, input:focus-visible, .day-row:focus-visible {
      outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px;
    }
    select, input[type="text"] {
      font: inherit; color: var(--primary-text-color);
      background: var(--secondary-background-color, var(--card-background-color, #fff));
      border: 1px solid var(--divider-color, #ccc); border-radius: 8px;
      min-height: 36px; padding: 4px 8px; box-sizing: border-box;
    }
    select:disabled { opacity: 0.6; }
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
    .badge.active {
      color: var(--success-color, #43a047); border-color: var(--success-color, #43a047);
    }
    .status .spacer { flex: 1; }
    .info { margin-top: 6px; font-size: 0.9em; color: var(--secondary-text-color, #727272); line-height: 1.5; }
    .info strong { color: var(--primary-text-color); font-weight: 500; }
    .info .sep { margin: 0 6px; }
    .bar-msg {
      margin-top: 8px; padding: 8px 10px; border-radius: 8px; font-size: 0.9em; line-height: 1.4;
      background: var(--secondary-background-color, rgba(127,127,127,0.1));
      display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
    }
    .bar-msg .text { flex: 1 1 180px; }
    .bar-msg .actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .bar-msg.warn { border-left: 4px solid var(--warning-color, #ffa600); }
    .bar-msg.error { border-left: 4px solid var(--error-color, #db4437); }
    .bar-msg.success { border-left: 4px solid var(--success-color, #43a047); }
    .bar-msg.info { border-left: 4px solid var(--info-color, var(--primary-color, #03a9f4)); }
    .week { margin-top: 12px; }
    .axis { position: relative; height: 18px; margin-left: 30px; font-size: 0.72em; color: var(--secondary-text-color, #727272); }
    .axis .lbl { position: absolute; bottom: 4px; transform: translateX(-50%); white-space: nowrap; }
    .axis .lbl.first { transform: none; }
    .axis .lbl.last { transform: translateX(-100%); }
    .axis .ticks {
      position: absolute; left: 0; right: 0; bottom: 0; height: 3px;
      background-image: linear-gradient(to right, var(--divider-color, #ccc) 0 1px, transparent 1px);
      background-size: calc(100% / 24) 100%; background-repeat: repeat-x;
    }
    .axis .lbl.minor { display: none; }
    @container (min-width: 520px) { .axis .lbl.minor { display: block; } }
    .day-row {
      display: flex; align-items: center; gap: 6px; padding: 3px 0; cursor: pointer;
      border-radius: 6px; -webkit-tap-highlight-color: transparent;
    }
    .day-row:hover .bar { filter: brightness(1.04); }
    .day-label {
      width: 24px; flex: none; font-size: 0.85em; font-weight: 500;
      color: var(--secondary-text-color, #727272);
    }
    .day-row.today .day-label { color: var(--primary-color, #03a9f4); }
    .day-row.selected .day-label { color: var(--primary-text-color); }
    .bar {
      position: relative; flex: 1; height: 28px; border-radius: 6px; overflow: hidden;
      background: var(--secondary-background-color, rgba(127,127,127,0.15));
    }
    .day-row.selected .bar { box-shadow: 0 0 0 2px var(--primary-color, #03a9f4); }
    .day-row.invalid .bar { box-shadow: 0 0 0 2px var(--error-color, #db4437); }
    .seg {
      position: absolute; top: 0; bottom: 0; container-type: inline-size;
      display: flex; align-items: center; justify-content: center; overflow: hidden;
      box-shadow: inset 1px 0 0 rgba(0,0,0,0.18);
    }
    .seg:first-child { box-shadow: none; }
    .seg span { font-size: 11px; font-weight: 500; white-space: nowrap; pointer-events: none; }
    @container (max-width: 25px) { .seg span { display: none; } }
    .bar .hours {
      position: absolute; left: 0; right: 0; bottom: 0; height: 5px; pointer-events: none;
      background-image: linear-gradient(to right, rgba(0,0,0,0.28) 0 1px, transparent 1px);
      background-size: calc(100% / 24) 100%; background-repeat: repeat-x;
    }
    .bar .now {
      position: absolute; top: 0; bottom: 0; width: 2px; margin-left: -1px; pointer-events: none;
      background: var(--primary-text-color, #212121);
      box-shadow: 0 0 0 1px var(--card-background-color, #fff);
    }
    .bar .empty {
      position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
      font-size: 0.75em; color: var(--secondary-text-color, #727272);
    }
    .hint { margin-top: 6px; font-size: 0.8em; color: var(--secondary-text-color, #727272); }
    .editor {
      margin: 4px 0 8px 30px; padding: 8px 10px 10px; border-radius: 8px;
      border: 1px solid var(--divider-color, #ccc);
    }
    .editor-head { display: flex; align-items: center; gap: 8px; }
    .editor-head .name { flex: 1; font-weight: 500; }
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
    .temp .unit { font-size: 0.85em; color: var(--secondary-text-color, #727272); margin-left: 2px; }
    .temp button.icon { width: 32px; height: 32px; min-height: 32px; border-color: var(--divider-color, #ccc); }
    .point .grow { flex: 1; }
    .point .until { font-size: 0.8em; color: var(--secondary-text-color, #727272); white-space: nowrap; }
    .point button.delete { color: var(--error-color, #db4437); }
    .point.ro { gap: 10px; font-variant-numeric: tabular-nums; }
    .point.ro .t { min-width: 44px; }
    .point.has-error select, .point.has-error input { border-color: var(--error-color, #db4437); }
    .errors { margin: 8px 0 0; padding: 0 0 0 18px; color: var(--error-color, #db4437); font-size: 0.85em; line-height: 1.4; }
    .editor .add { margin-top: 8px; }
    .note { font-size: 0.8em; color: var(--secondary-text-color, #727272); margin-top: 6px; }
    .copy { margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--divider-color, #ccc); }
    .copy .label { font-size: 0.85em; color: var(--secondary-text-color, #727272); margin-bottom: 6px; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    .chip {
      display: inline-flex; align-items: center; gap: 4px; padding: 4px 8px; border-radius: 999px;
      border: 1px solid var(--divider-color, #ccc); font-size: 0.85em; cursor: pointer; user-select: none;
      min-height: 28px; box-sizing: border-box;
    }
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
  `;

  // -------------------------------------------------------------------- card

  class BoschScheduleCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._config = {};
      this._hass = null;
      this._rooms = null; // null until the first successful load
      this._loading = false;
      this._loadError = null;
      this._lastFetch = 0;
      this._roomId = null;
      this._scheduleId = null;
      this._draft = null; // {roomId, scheduleId, profiles} while editing
      this._editDay = null;
      this._copyTargets = new Set();
      this._pendingSelect = null; // {roomId, scheduleId} waiting for "discard changes?"
      this._confirmActivate = false;
      this._busy = null; // "save" | "activate" | null
      this._notice = null; // {kind, text, area}
      this._noticeTimer = null;
      this._isAdmin = false;
      this._lang = "en";
      this._renderTimer = null;
      this._renderedMinute = -1;
      this._onVisibility = () => {
        if (document.visibilityState === "visible") this._refreshIfStale();
      };
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
      this.shadowRoot.addEventListener("change", (ev) => this._onChange(ev));
      this.shadowRoot.addEventListener("keydown", (ev) => this._onKeyDown(ev));
    }

    // ---- Lovelace API

    static getStubConfig() {
      return {};
    }

    setConfig(config) {
      if (!config || typeof config !== "object") throw new Error("Invalid configuration");
      if (config.room !== undefined && typeof config.room !== "string") {
        throw new Error("'room' must be a room_id string, e.g. hz_1");
      }
      if (config.title !== undefined && typeof config.title !== "string") {
        throw new Error("'title' must be a string");
      }
      const roomChanged = config.room !== this._config.room;
      this._config = { ...config };
      if (roomChanged && config.room && this._rooms && !this._isDirty()) {
        if (this._rooms.some((room) => room.room_id === config.room)) this._applySelect(config.room, null);
      }
      this._scheduleRender();
    }

    set hass(hass) {
      const first = !this._hass;
      this._hass = hass;
      const isAdmin = Boolean(hass && hass.user && hass.user.is_admin);
      const lang = pickLang((hass && hass.locale && hass.locale.language) || (hass && hass.language));
      const minute = Math.floor(Date.now() / 60000);
      let needsRender = first || isAdmin !== this._isAdmin || lang !== this._lang;
      // Keep the "now" marker roughly current, but never re-render while the
      // user interacts with an input inside the card.
      if (!needsRender && minute !== this._renderedMinute && !this.shadowRoot.activeElement) needsRender = true;
      this._isAdmin = isAdmin;
      this._lang = lang;
      if (!isAdmin) {
        this._confirmActivate = false;
      }
      if (this._rooms === null && !this._loading && !this._loadError && hass) this._loadRooms(false);
      if (needsRender) this._scheduleRender();
    }

    get hass() {
      return this._hass;
    }

    getCardSize() {
      return 8;
    }

    getGridOptions() {
      return { columns: 12, min_columns: 6 };
    }

    connectedCallback() {
      document.addEventListener("visibilitychange", this._onVisibility);
      if (this._hass && this._rooms !== null) this._refreshIfStale();
      this._scheduleRender();
    }

    disconnectedCallback() {
      document.removeEventListener("visibilitychange", this._onVisibility);
    }

    // ---- data

    get _s() {
      return STRINGS[this._lang] || STRINGS.en;
    }

    _fmtTemp(temp, minFraction = 0) {
      if (!Number.isFinite(temp)) return "–";
      return new Intl.NumberFormat(this._lang === "de" ? "de-DE" : "en-US", {
        minimumFractionDigits: minFraction,
        maximumFractionDigits: 1,
      }).format(temp);
    }

    _refreshIfStale() {
      if (!this._hass || this._loading || this._busy) return;
      if (Date.now() - this._lastFetch < REFRESH_MIN_INTERVAL_MS) return;
      this._loadRooms(true);
    }

    async _loadRooms(silent) {
      if (!this._hass || this._loading) return;
      this._loading = true;
      if (!silent) {
        this._loadError = null;
        this._scheduleRender();
      }
      try {
        const rooms = await this._hass.callWS({ type: "bosch_shc_schedule/rooms" });
        if (!Array.isArray(rooms)) throw new Error("unexpected response");
        this._rooms = rooms;
        this._loadError = null;
        this._ensureSelection();
      } catch (err) {
        if (this._rooms === null) this._loadError = errorMessage(err);
        else this._setNotice("error", format(this._s.load_error, { msg: errorMessage(err) }), "top");
      } finally {
        this._loading = false;
        this._lastFetch = Date.now();
        this._scheduleRender();
      }
    }

    _ensureSelection() {
      const rooms = this._rooms || [];
      if (!rooms.some((room) => room.room_id === this._roomId)) {
        const preferred = rooms.find((room) => room.room_id === this._config.room);
        this._roomId = (preferred || rooms[0] || {}).room_id ?? null;
        this._scheduleId = null;
      }
      const room = this._room();
      const schedules = (room && room.schedules) || [];
      if (!schedules.some((schedule) => schedule.id === this._scheduleId)) {
        const active = schedules.find((schedule) => schedule.id === room.active_schedule_id);
        this._scheduleId = (active || schedules[0] || {}).id ?? null;
      }
      if (this._draft && (this._draft.roomId !== this._roomId || this._draft.scheduleId !== this._scheduleId)) {
        this._draft = null;
        this._editDay = null;
      }
    }

    _room() {
      return (this._rooms || []).find((room) => room.room_id === this._roomId) || null;
    }

    _schedule() {
      const room = this._room();
      return (room && (room.schedules || []).find((schedule) => schedule.id === this._scheduleId)) || null;
    }

    _scheduleName(schedule) {
      return schedule && schedule.name ? schedule.name : this._s.unnamed;
    }

    _hasDraft() {
      return Boolean(
        this._draft && this._draft.roomId === this._roomId && this._draft.scheduleId === this._scheduleId,
      );
    }

    _profiles() {
      if (this._hasDraft()) return this._draft.profiles;
      const schedule = this._schedule();
      return normalizeProfiles(schedule && schedule.profiles);
    }

    _isDirty() {
      if (!this._hasDraft()) return false;
      const schedule = this._schedule();
      return JSON.stringify(this._draft.profiles) !== JSON.stringify(normalizeProfiles(schedule && schedule.profiles));
    }

    _canEdit() {
      const schedule = this._schedule();
      return this._isAdmin && Boolean(schedule) && schedule.type !== "SYSTEM";
    }

    _isActive() {
      const room = this._room();
      return Boolean(room && this._scheduleId && room.active_schedule_id === this._scheduleId);
    }

    _draftProfiles() {
      if (!this._hasDraft()) {
        const schedule = this._schedule();
        this._draft = {
          roomId: this._roomId,
          scheduleId: this._scheduleId,
          profiles: normalizeProfiles(schedule && schedule.profiles),
        };
      }
      return this._draft.profiles;
    }

    _dayErrors(day, profiles = this._profiles()) {
      return validateDay(profiles[day], this._s, (temp) => this._fmtTemp(temp));
    }

    _setNotice(kind, text, area) {
      clearTimeout(this._noticeTimer);
      this._notice = text ? { kind, text, area } : null;
      if (kind === "success") {
        const notice = this._notice;
        this._noticeTimer = setTimeout(() => {
          if (this._notice === notice) {
            this._notice = null;
            this._scheduleRender();
          }
        }, SUCCESS_NOTICE_MS);
      }
    }

    _replaceRoom(room) {
      if (!room || typeof room !== "object" || !room.room_id) {
        // Unexpected response shape: fall back to a full reload.
        this._loadRooms(true);
        return;
      }
      const rooms = (this._rooms || []).slice();
      const index = rooms.findIndex((item) => item.room_id === room.room_id);
      if (index >= 0) rooms[index] = room;
      else rooms.push(room);
      this._rooms = rooms;
      this._lastFetch = Date.now();
    }

    // ---- selection

    _requestSelect(roomId, scheduleId) {
      if (roomId === this._roomId && (scheduleId === null || scheduleId === this._scheduleId)) return;
      if (this._isDirty()) {
        this._pendingSelect = { roomId, scheduleId };
        this._setNotice(null, null);
      } else {
        this._applySelect(roomId, scheduleId);
      }
    }

    _applySelect(roomId, scheduleId) {
      this._roomId = roomId;
      this._scheduleId = scheduleId;
      this._draft = null;
      this._editDay = null;
      this._copyTargets.clear();
      this._pendingSelect = null;
      this._confirmActivate = false;
      this._setNotice(null, null);
      this._ensureSelection();
    }

    // ---- editing

    _addPoint(day) {
      const points = this._draftProfiles()[day];
      if (points.length === 0) {
        points.push({ time: "00:00", temperature: DEFAULT_TEMP });
        return;
      }
      // Insert into the largest gap, on the raster, after the point that opens it.
      let best = null;
      points.forEach((point, index) => {
        const start = parseTime(point.time);
        if (start === null) return;
        let end = MINUTES_PER_DAY;
        for (let j = index + 1; j < points.length; j++) {
          const next = parseTime(points[j].time);
          if (next !== null && next > start) {
            end = next;
            break;
          }
        }
        if (!best || end - start > best.end - best.start) best = { index, start, end };
      });
      if (!best) {
        points.push({ time: "00:00", temperature: DEFAULT_TEMP });
        return;
      }
      const startOnRaster = Math.ceil(best.start / RASTER_MINUTES) * RASTER_MINUTES;
      let time = startOnRaster + Math.floor((best.end - startOnRaster) / 2 / RASTER_MINUTES) * RASTER_MINUTES;
      if (time <= best.start) time = startOnRaster + RASTER_MINUTES;
      if (time <= best.start || time >= best.end || time >= MINUTES_PER_DAY) {
        this._setNotice("error", this._s.no_room_for_point, "editor");
        return;
      }
      const temperature = Number.isFinite(points[best.index].temperature)
        ? points[best.index].temperature
        : DEFAULT_TEMP;
      points.splice(best.index + 1, 0, { time: formatTime(time), temperature });
    }

    _setPointTime(day, index, part, value) {
      const point = this._draftProfiles()[day][index];
      if (!point || index === 0) return;
      const current = parseTime(point.time);
      let hours = current === null ? 0 : Math.floor(current / 60);
      let minutes = current === null ? 0 : current % 60;
      if (part === "hour") hours = Number(value);
      else minutes = Number(value);
      point.time = formatTime(hours * 60 + minutes);
    }

    _stepTemp(day, index, direction) {
      const point = this._draftProfiles()[day][index];
      if (!point) return;
      const base = Number.isFinite(point.temperature) ? point.temperature : DEFAULT_TEMP;
      // Off-grid values snap to the next grid value in the chosen direction.
      const steps = base / TEMP_STEP;
      const onGrid = Math.abs(steps - Math.round(steps)) < 1e-9;
      let next;
      if (onGrid) next = (Math.round(steps) + direction) * TEMP_STEP;
      else next = (direction > 0 ? Math.ceil(steps) : Math.floor(steps)) * TEMP_STEP;
      next = Math.min(MAX_TEMP, Math.max(MIN_TEMP, next));
      point.temperature = Math.round(next * 10) / 10;
    }

    _copyDay(day) {
      const s = this._s;
      const profiles = this._draftProfiles();
      if (this._dayErrors(day, profiles).length) {
        this._setNotice("error", s.copy_invalid, "editor");
        return;
      }
      const targets = DAYS.filter((target) => target !== day && this._copyTargets.has(target));
      if (!targets.length) {
        this._setNotice("error", s.copy_none, "editor");
        return;
      }
      for (const target of targets) profiles[target] = clonePoints(profiles[day]);
      this._copyTargets.clear();
      const names = targets.map((target) => s.days_short[DAYS.indexOf(target)]).join(", ");
      this._setNotice("success", format(s.copied, { days: names }), "editor");
    }

    async _save() {
      const s = this._s;
      if (!this._isDirty() || this._busy || !this._canEdit()) return;
      const profiles = this._draft.profiles;
      if (DAYS.some((day) => this._dayErrors(day, profiles).length)) {
        this._setNotice("error", s.save_invalid, "bottom");
        this._scheduleRender();
        return;
      }
      const roomId = this._roomId;
      const scheduleId = this._scheduleId;
      this._busy = "save";
      this._setNotice(null, null);
      this._scheduleRender();
      try {
        const room = await this._hass.callWS({
          type: "bosch_shc_schedule/update",
          room_id: roomId,
          schedule_id: scheduleId,
          profiles: normalizeProfiles(profiles),
        });
        this._replaceRoom(room);
        if (this._draft && this._draft.roomId === roomId && this._draft.scheduleId === scheduleId) {
          this._draft = null;
        }
        this._ensureSelection();
        this._setNotice("success", s.saved, "bottom");
      } catch (err) {
        this._setNotice("error", format(s.save_error, { msg: errorMessage(err) }), "bottom");
      } finally {
        this._busy = null;
        this._scheduleRender();
      }
    }

    _discard() {
      this._draft = null;
      this._copyTargets.clear();
      this._setNotice(null, null);
    }

    async _activate() {
      const s = this._s;
      if (!this._isAdmin || this._busy || this._isDirty()) return;
      const schedule = this._schedule();
      if (!schedule) return;
      this._busy = "activate";
      this._setNotice(null, null);
      this._scheduleRender();
      try {
        const room = await this._hass.callWS({
          type: "bosch_shc_schedule/activate",
          room_id: this._roomId,
          schedule_id: schedule.id,
        });
        this._replaceRoom(room);
        this._ensureSelection();
        this._confirmActivate = false;
        this._setNotice("success", format(s.activated, { schedule: this._scheduleName(schedule) }), "top");
      } catch (err) {
        this._confirmActivate = false;
        this._setNotice("error", format(s.activate_error, { msg: errorMessage(err) }), "top");
      } finally {
        this._busy = null;
        this._scheduleRender();
      }
    }

    // ---- events

    _onKeyDown(ev) {
      const row = ev.target.closest && ev.target.closest(".day-row");
      if (row && ev.target === row && (ev.key === "Enter" || ev.key === " ")) {
        ev.preventDefault();
        row.click();
      }
    }

    _onClick(ev) {
      const target = ev.target.closest("[data-action]");
      if (!target || target.disabled) return;
      const action = target.dataset.action;
      const day = target.dataset.day || this._editDay;
      const index = Number(target.dataset.index);
      switch (action) {
        case "open-day":
          if (this._editDay === target.dataset.day) {
            this._editDay = null;
          } else {
            this._editDay = target.dataset.day;
            this._copyTargets.clear();
          }
          if (this._notice && this._notice.area === "editor") this._setNotice(null, null);
          break;
        case "close-day":
          this._editDay = null;
          break;
        case "add-point":
          if (!this._canEdit()) return;
          this._addPoint(day);
          break;
        case "delete-point":
          if (!this._canEdit() || index === 0) return;
          this._draftProfiles()[day].splice(index, 1);
          break;
        case "temp-dec":
        case "temp-inc":
          if (!this._canEdit()) return;
          this._stepTemp(day, index, action === "temp-inc" ? 1 : -1);
          break;
        case "copy-all": {
          const others = DAYS.filter((item) => item !== day);
          const all = others.every((item) => this._copyTargets.has(item));
          this._copyTargets.clear();
          if (!all) others.forEach((item) => this._copyTargets.add(item));
          break;
        }
        case "copy":
          if (!this._canEdit()) return;
          this._copyDay(day);
          break;
        case "save":
          this._save();
          return;
        case "discard":
          this._discard();
          break;
        case "activate":
          if (this._isDirty()) {
            this._setNotice("error", this._s.activate_dirty, "top");
          } else {
            this._confirmActivate = true;
          }
          break;
        case "activate-yes":
          this._activate();
          return;
        case "activate-no":
          this._confirmActivate = false;
          break;
        case "switch-yes":
          if (this._pendingSelect) this._applySelect(this._pendingSelect.roomId, this._pendingSelect.scheduleId);
          break;
        case "switch-no":
          this._pendingSelect = null;
          break;
        case "reload":
          if (this._rooms === null) this._loadRooms(false);
          else this._loadRooms(true);
          return;
        case "dismiss":
          this._setNotice(null, null);
          break;
        default:
          return;
      }
      this._scheduleRender();
    }

    _onChange(ev) {
      const target = ev.target;
      const action = target.dataset && target.dataset.action;
      if (!action) return;
      const day = this._editDay;
      const index = Number(target.dataset.index);
      switch (action) {
        case "select-room":
          this._requestSelect(target.value, null);
          break;
        case "select-schedule":
          this._requestSelect(this._roomId, target.value);
          break;
        case "hour":
        case "minute":
          if (!this._canEdit() || !day) return;
          this._setPointTime(day, index, action, target.value);
          break;
        case "temp": {
          if (!this._canEdit() || !day) return;
          const point = this._draftProfiles()[day][index];
          if (point) point.temperature = toTemp(target.value);
          break;
        }
        case "copy-target":
          if (target.checked) this._copyTargets.add(target.dataset.day);
          else this._copyTargets.delete(target.dataset.day);
          break;
        default:
          return;
      }
      this._scheduleRender();
    }

    // ---- rendering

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
      const root = this.shadowRoot;
      const active = root.activeElement;
      const focusKey = active && active.dataset ? active.dataset.focus : null;
      this._renderedMinute = Math.floor(Date.now() / 60000);
      root.innerHTML = `<style>${STYLES}</style><ha-card><div class="card">${this._renderBody()}</div></ha-card>`;
      if (focusKey) {
        const next = root.querySelector(`[data-focus="${CSS.escape(focusKey)}"]`);
        if (next) next.focus({ preventScroll: true });
      }
    }

    _renderNotice(area) {
      const notice = this._notice;
      if (!notice || notice.area !== area) return "";
      return `
        <div class="bar-msg ${escapeHtml(notice.kind)}" role="${notice.kind === "error" ? "alert" : "status"}">
          <span class="text">${escapeHtml(notice.text)}</span>
          <button class="icon" data-action="dismiss" data-focus="dismiss" aria-label="${escapeHtml(this._s.close)}">×</button>
        </div>`;
    }

    _renderBody() {
      const s = this._s;
      const title = this._config.title !== undefined ? this._config.title : s.title;
      const header = `
        <div class="header">
          <div class="title">${escapeHtml(title)}</div>
          <button class="icon" data-action="reload" data-focus="reload" title="${escapeHtml(s.refresh)}"
            aria-label="${escapeHtml(s.refresh)}" ${this._loading || this._busy ? "disabled" : ""}>⟳</button>
        </div>`;

      if (!this._hass || (this._rooms === null && !this._loadError)) {
        return `${header}<div class="loading">${escapeHtml(s.loading)}</div>`;
      }
      if (this._rooms === null) {
        return `${header}
          <div class="bar-msg error" role="alert">
            <span class="text">${escapeHtml(format(s.load_error, { msg: this._loadError }))}</span>
            <span class="actions"><button data-action="reload" data-focus="retry">${escapeHtml(s.retry)}</button></span>
          </div>`;
      }
      if (this._rooms.length === 0) {
        return `${header}<div class="bar-msg info"><span class="text">${escapeHtml(s.no_rooms)}</span></div>`;
      }

      const room = this._room();
      const schedule = this._schedule();
      const busy = Boolean(this._busy);
      const roomOptions = this._rooms
        .map(
          (item) =>
            `<option value="${escapeHtml(item.room_id)}" ${item.room_id === this._roomId ? "selected" : ""}>${escapeHtml(item.name || item.room_id)}</option>`,
        )
        .join("");
      const scheduleOptions = ((room && room.schedules) || [])
        .map((item) => {
          let label = this._scheduleName(item);
          if (room.active_schedule_id === item.id) label += ` — ${s.active}`;
          if (item.type === "SYSTEM" && !/system/i.test(label)) label += ` (${s.badge_system})`;
          return `<option value="${escapeHtml(item.id)}" ${item.id === this._scheduleId ? "selected" : ""}>${escapeHtml(label)}</option>`;
        })
        .join("");

      let html = `${header}
        <div class="pickers">
          <label class="field"><span>${escapeHtml(s.room)}</span>
            <select data-action="select-room" data-focus="select-room" ${busy ? "disabled" : ""}>${roomOptions}</select>
          </label>
          <label class="field"><span>${escapeHtml(s.schedule)}</span>
            <select data-action="select-schedule" data-focus="select-schedule" ${busy || !scheduleOptions ? "disabled" : ""}>${scheduleOptions}</select>
          </label>
        </div>`;

      if (this._pendingSelect) {
        html += `
          <div class="bar-msg warn" role="alert">
            <span class="text">${escapeHtml(format(s.switch_confirm, { schedule: this._scheduleName(schedule) }))}</span>
            <span class="actions">
              <button class="danger" data-action="switch-yes" data-focus="switch-yes">${escapeHtml(s.switch_yes)}</button>
              <button data-action="switch-no" data-focus="switch-no">${escapeHtml(s.cancel)}</button>
            </span>
          </div>`;
      }

      html += this._renderInfo(room);

      if (!schedule) {
        html += `<div class="bar-msg info"><span class="text">${escapeHtml(s.no_schedules)}</span></div>`;
        html += this._renderNotice("top");
        return html;
      }

      html += this._renderStatus(room, schedule);
      html += this._renderNotice("top");
      html += this._renderWeek();
      html += `<div class="hint">${escapeHtml(this._canEdit() ? s.hint_edit : s.hint_view)}</div>`;
      html += this._renderFooter();
      if (!this._isDirty()) html += this._renderNotice("bottom");
      return html;
    }

    _renderInfo(room) {
      const s = this._s;
      if (!room) return "";
      const active = (room.schedules || []).find((item) => item.id === room.active_schedule_id);
      let text = `${escapeHtml(s.active_schedule)}: <strong>${escapeHtml(
        active ? this._scheduleName(active) : s.no_active_schedule,
      )}</strong>`;
      const next = room.next_change;
      if (next && (next.time || Number.isFinite(toTemp(next.temperature)))) {
        const when = this._formatNextTime(next.time);
        const temp = toTemp(next.temperature);
        const tempText = Number.isFinite(temp) ? `${this._fmtTemp(temp, 1)} °C` : "";
        text += `<span class="sep">·</span>${escapeHtml(s.next_change)}: <strong>${escapeHtml(
          [when, tempText].filter(Boolean).join(" → "),
        )}</strong>`;
      }
      return `<div class="info">${text}</div>`;
    }

    _formatNextTime(value) {
      if (value === null || value === undefined || value === "") return "";
      const text = String(value);
      if (/^\d{1,2}:\d{2}$/.test(text)) return text;
      const date = new Date(text);
      if (Number.isNaN(date.getTime())) return text;
      const locale = this._lang === "de" ? "de-DE" : "en-US";
      const time = date.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
      const now = new Date();
      if (date.toDateString() === now.toDateString()) return time;
      return `${date.toLocaleDateString(locale, { weekday: "short" })} ${time}`;
    }

    _renderStatus(room, schedule) {
      const s = this._s;
      const isActive = this._isActive();
      const badges = [
        `<span class="badge ${isActive ? "active" : ""}">${isActive ? "● " : ""}${escapeHtml(
          isActive ? s.badge_active : s.badge_inactive,
        )}</span>`,
      ];
      if (schedule.type === "SYSTEM") badges.push(`<span class="badge">${escapeHtml(s.badge_system)}</span>`);
      if (!this._canEdit()) badges.push(`<span class="badge">${escapeHtml(s.badge_read_only)}</span>`);

      let activate = "";
      if (this._isAdmin && !isActive && !this._confirmActivate) {
        activate = `<button class="primary" data-action="activate" data-focus="activate" ${
          this._busy ? "disabled" : ""
        }>${escapeHtml(s.activate)}</button>`;
      }
      let html = `<div class="status">${badges.join("")}<span class="spacer"></span>${activate}</div>`;

      if (this._isAdmin && !isActive && this._confirmActivate) {
        const busy = this._busy === "activate";
        html += `
          <div class="bar-msg warn">
            <span class="text">${escapeHtml(
              format(s.activate_confirm, { schedule: this._scheduleName(schedule), room: room.name || room.room_id }),
            )}</span>
            <span class="actions">
              <button class="primary" data-action="activate-yes" data-focus="activate-yes" ${this._busy ? "disabled" : ""}>${escapeHtml(
                busy ? s.activating : s.activate_yes,
              )}</button>
              <button data-action="activate-no" data-focus="activate-no" ${this._busy ? "disabled" : ""}>${escapeHtml(s.cancel)}</button>
            </span>
          </div>`;
      }
      if (!this._isAdmin) {
        html += `<div class="note">${escapeHtml(s.read_only_user)}</div>`;
      } else if (schedule.type === "SYSTEM") {
        html += `<div class="note">${escapeHtml(s.read_only_system)}</div>`;
      }
      return html;
    }

    _renderWeek() {
      const s = this._s;
      const profiles = this._profiles();
      const hasDraft = this._hasDraft();
      const now = new Date();
      const todayIndex = (now.getDay() + 6) % 7;
      const nowMinutes = now.getHours() * 60 + now.getMinutes();

      let axis = "";
      for (let hour = 0; hour <= 24; hour += 3) {
        const cls = ["lbl"];
        if (hour % 6 !== 0) cls.push("minor");
        if (hour === 0) cls.push("first");
        if (hour === 24) cls.push("last");
        axis += `<span class="${cls.join(" ")}" style="left:${(hour / 24) * 100}%">${hour}</span>`;
      }

      let rows = "";
      DAYS.forEach((day, dayIndex) => {
        const points = profiles[day];
        const invalid = hasDraft && this._dayErrors(day, profiles).length > 0;
        const selected = this._editDay === day;
        const cls = ["day-row"];
        if (selected) cls.push("selected");
        if (invalid) cls.push("invalid");
        if (dayIndex === todayIndex) cls.push("today");

        let bar = "";
        const segments = toSegments(points);
        if (!segments.length) {
          bar = `<div class="empty">${escapeHtml(s.no_data)}</div>`;
        }
        for (const segment of segments) {
          const color = tempColor(segment.temperature);
          const left = (segment.start / MINUTES_PER_DAY) * 100;
          const width = ((segment.end - segment.start) / MINUTES_PER_DAY) * 100;
          const temp = this._fmtTemp(segment.temperature);
          const tip = `${formatTime(segment.start)}–${formatTime(segment.end)} · ${temp} °C`;
          bar += `<div class="seg" style="left:${left}%;width:${width}%;background:${color.bg};color:${color.fg}" title="${escapeHtml(
            tip,
          )}"><span>${escapeHtml(temp)}</span></div>`;
        }
        bar += `<div class="hours"></div>`;
        if (dayIndex === todayIndex) {
          bar += `<div class="now" style="left:${(nowMinutes / MINUTES_PER_DAY) * 100}%"></div>`;
        }
        rows += `
          <div class="${cls.join(" ")}" role="button" tabindex="0" data-action="open-day" data-day="${day}"
            data-focus="day-${day}" aria-expanded="${selected}" aria-label="${escapeHtml(s.days_long[dayIndex])}">
            <div class="day-label">${escapeHtml(s.days_short[dayIndex])}</div>
            <div class="bar">${bar}</div>
          </div>`;
        if (selected) rows += this._renderEditor(day, dayIndex, profiles);
      });

      return `<div class="week"><div class="axis">${axis}<div class="ticks"></div></div>${rows}</div>`;
    }

    _renderEditor(day, dayIndex, profiles) {
      const s = this._s;
      const points = profiles[day] || [];
      const editable = this._canEdit();
      const busy = Boolean(this._busy);
      const errors = editable && this._hasDraft() ? this._dayErrors(day, profiles) : [];

      const pointRows = points
        .map((point, index) => {
          const minutes = parseTime(point.time);
          const color = tempColor(point.temperature);
          const nextMinutes = index + 1 < points.length ? parseTime(points[index + 1].time) : MINUTES_PER_DAY;
          const until =
            minutes !== null && nextMinutes !== null && nextMinutes > minutes
              ? format(s.until, { time: nextMinutes === MINUTES_PER_DAY ? "24:00" : formatTime(nextMinutes) })
              : "";
          const swatch = `<span class="swatch" style="background:${color.bg}"></span>`;
          if (!editable) {
            return `
              <div class="point ro">${swatch}
                <span class="t">${escapeHtml(point.time)}</span>
                <span>${escapeHtml(this._fmtTemp(point.temperature, 1))} °C</span>
                <span class="until">${escapeHtml(until)}</span>
              </div>`;
          }
          const n = index + 1;
          const pointErrors = validateDay([point], s, (t) => this._fmtTemp(t)).some((msg) => msg !== s.err_first);
          let timeHtml;
          if (index === 0) {
            timeHtml = `<span class="fixed" title="${escapeHtml(s.first_fixed)}">${escapeHtml(point.time)} 🔒</span>`;
          } else {
            const hours = minutes === null ? null : Math.floor(minutes / 60);
            const mins = minutes === null ? null : minutes % 60;
            let hourOptions = minutes === null ? `<option value="" selected>--</option>` : "";
            for (let h = 0; h < 24; h++) {
              hourOptions += `<option value="${h}" ${h === hours ? "selected" : ""}>${String(h).padStart(2, "0")}</option>`;
            }
            const minuteValues = [0, 15, 30, 45];
            if (mins !== null && !minuteValues.includes(mins)) minuteValues.push(mins);
            minuteValues.sort((a, b) => a - b);
            let minuteOptions = minutes === null ? `<option value="" selected>--</option>` : "";
            for (const m of minuteValues) {
              minuteOptions += `<option value="${m}" ${m === mins ? "selected" : ""}>${String(m).padStart(2, "0")}</option>`;
            }
            timeHtml = `
              <select data-action="hour" data-index="${index}" data-focus="hour-${index}" aria-label="${escapeHtml(
                `${s.hour} ${n}`,
              )}" ${busy ? "disabled" : ""}>${hourOptions}</select>:<select data-action="minute" data-index="${index}"
                data-focus="minute-${index}" aria-label="${escapeHtml(`${s.minute} ${n}`)}" ${busy ? "disabled" : ""}>${minuteOptions}</select>`;
          }
          // Text input (not type=number) so the decimal separator follows the
          // card language instead of the browser locale; parsing accepts both.
          const tempValue = Number.isFinite(point.temperature) ? this._fmtTemp(point.temperature, 1) : "";
          return `
            <div class="point ${pointErrors || (index > 0 && minutes !== null && points[index - 1] && parseTime(points[index - 1].time) !== null && minutes <= parseTime(points[index - 1].time)) ? "has-error" : ""}">
              ${swatch}
              <span class="time">${timeHtml}</span>
              <span class="temp">
                <button class="icon" data-action="temp-dec" data-index="${index}" data-focus="dec-${index}"
                  aria-label="${escapeHtml(s.decrease)}" ${busy ? "disabled" : ""}>−</button>
                <input type="text" inputmode="decimal" autocomplete="off" enterkeyhint="done"
                  value="${escapeHtml(tempValue)}" data-action="temp" data-index="${index}" data-focus="temp-${index}"
                  aria-label="${escapeHtml(`${s.temperature} ${n}`)}" ${busy ? "disabled" : ""}>
                <button class="icon" data-action="temp-inc" data-index="${index}" data-focus="inc-${index}"
                  aria-label="${escapeHtml(s.increase)}" ${busy ? "disabled" : ""}>+</button>
                <span class="unit">°C</span>
              </span>
              <span class="grow"><span class="until">${escapeHtml(until)}</span></span>
              ${
                index === 0
                  ? `<span class="icon-spacer" style="width:36px;flex:none"></span>`
                  : `<button class="icon delete" data-action="delete-point" data-index="${index}" data-focus="del-${index}"
                      aria-label="${escapeHtml(format(s.delete_point, { n }))}" title="${escapeHtml(
                        format(s.delete_point, { n }),
                      )}" ${busy ? "disabled" : ""}>🗑</button>`
              }
            </div>`;
        })
        .join("");

      let html = `
        <div class="editor">
          <div class="editor-head">
            <span class="name">${escapeHtml(s.days_long[dayIndex])}</span>
            <button class="icon" data-action="close-day" data-focus="close-day" aria-label="${escapeHtml(s.close)}">×</button>
          </div>
          <div class="points">${pointRows || `<div class="note">${escapeHtml(s.no_data)}</div>`}</div>`;

      if (errors.length) {
        html += `<ul class="errors" role="alert">${errors.map((msg) => `<li>${escapeHtml(msg)}</li>`).join("")}</ul>`;
      }

      if (editable) {
        html += `
          <button class="ghost add" data-action="add-point" data-focus="add-point" ${busy ? "disabled" : ""}>+ ${escapeHtml(
            s.add_point,
          )}</button>
          <div class="copy">
            <div class="label">${escapeHtml(s.copy_to)}</div>
            <div class="chips">
              ${DAYS.filter((item) => item !== day)
                .map((item) => {
                  const idx = DAYS.indexOf(item);
                  return `<label class="chip"><input type="checkbox" data-action="copy-target" data-day="${item}"
                    data-focus="copy-${item}" ${this._copyTargets.has(item) ? "checked" : ""} ${busy ? "disabled" : ""}>${escapeHtml(
                      s.days_short[idx],
                    )}</label>`;
                })
                .join("")}
            </div>
            <div class="actions">
              <button data-action="copy-all" data-focus="copy-all" ${busy ? "disabled" : ""}>${escapeHtml(
                DAYS.every((item) => item === day || this._copyTargets.has(item)) ? s.copy_none_btn : s.copy_all,
              )}</button>
              <button data-action="copy" data-focus="copy" ${busy ? "disabled" : ""}>${escapeHtml(s.copy_btn)}</button>
            </div>
          </div>`;
      }
      html += this._renderNotice("editor");
      html += `</div>`;
      return html;
    }

    _renderFooter() {
      const s = this._s;
      if (!this._isDirty()) return "";
      const profiles = this._draft.profiles;
      const errors = [];
      DAYS.forEach((day, index) => {
        for (const msg of this._dayErrors(day, profiles)) errors.push(`${s.days_short[index]}: ${msg}`);
      });
      const saving = this._busy === "save";
      return `
        <div class="footer">
          ${errors.length ? `<ul class="errors">${errors.map((msg) => `<li>${escapeHtml(msg)}</li>`).join("")}</ul>` : ""}
          <div class="row">
            <span class="unsaved">● ${escapeHtml(s.unsaved)}</span>
            <span class="actions">
              <button data-action="discard" data-focus="discard" ${this._busy ? "disabled" : ""}>${escapeHtml(s.discard)}</button>
              <button class="primary" data-action="save" data-focus="save" ${
                this._busy || errors.length ? "disabled" : ""
              }>${escapeHtml(saving ? s.saving : s.save)}</button>
            </span>
          </div>
          ${this._renderNotice("bottom")}
        </div>`;
    }
  }

  if (!customElements.get(CARD_TYPE)) {
    customElements.define(CARD_TYPE, BoschScheduleCard);
    const docLang = pickLang(
      (document.documentElement && document.documentElement.lang) || (navigator && navigator.language),
    );
    window.customCards = window.customCards || [];
    if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
      window.customCards.push({
        type: CARD_TYPE,
        name: STRINGS[docLang].card_name,
        description: STRINGS[docLang].card_description,
        preview: false,
        documentationURL: "https://github.com/Mike-F362/hass-bosch-shc-schedule",
      });
    }
    console.info(`%c BOSCH-SCHEDULE-CARD %c ${CARD_VERSION} `, "background:#ea0016;color:#fff", "");
  }
})();
