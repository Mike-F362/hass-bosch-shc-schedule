// Unit tests for the pure helpers of bosch-schedule-card.js.
// Run from the repository root: node --test custom_components/bosch_shc_schedule/frontend/dev/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

/** Minimal custom element registry; whenDefined resolves via resolveWhenDefined(). */
function createRegistry() {
  const definitions = new Map();
  const waiting = new Map();
  return {
    definitions,
    get: (name) => definitions.get(name),
    define: (name, cls) => definitions.set(name, cls),
    whenDefined: (name) => new Promise((resolve) => waiting.set(name, resolve)),
    resolveWhenDefined: (name) => waiting.get(name)?.(),
  };
}

const CARD_SOURCE = readFileSync(fileURLToPath(new URL("../bosch-schedule-card.js", import.meta.url)), "utf8");

/** Run the card file in a sandbox with just enough DOM stubs to register it. */
function runCard({ registry = createRegistry(), isHomeAssistantPage = false } = {}) {
  const sandbox = {
    HTMLElement: class {},
    customElements: registry,
    document: {
      documentElement: { lang: "en" },
      querySelector: (selector) => (isHomeAssistantPage && selector === "home-assistant" ? {} : null),
    },
    navigator: { language: "en" },
    console: { info() {} },
    Intl,
  };
  sandbox.window = sandbox;
  vm.runInNewContext(CARD_SOURCE, sandbox);
  return sandbox;
}

function loadHelpers() {
  const registry = createRegistry();
  const sandbox = runCard({ registry });
  return { helpers: registry.get("bosch-schedule-card").helpers, customCards: sandbox.customCards };
}

const { helpers: h, customCards } = loadHelpers();
// Objects from the sandbox have foreign prototypes; compare plain copies.
const plain = (value) => JSON.parse(JSON.stringify(value));
const day = (...pairs) => pairs.map(([time, temperature]) => ({ time, temperature }));
const codes = (points) => plain(h.findDayProblems(points)).map((p) => `${p.index}:${p.code}`);
const slot = (points) => plain(h.findInsertSlot(points));

test("registers the card in the card picker", () => {
  assert.equal(customCards.length, 1);
  assert.equal(customCards[0].type, "bosch-schedule-card");
});

test("on a Home Assistant page the card waits for HA's registry", async () => {
  // HA swaps window.customElements for its scoped registry polyfill while it
  // starts; a define before that only reaches the native registry.
  const native = createRegistry();
  const sandbox = runCard({ registry: native, isHomeAssistantPage: true });
  assert.equal(native.get("bosch-schedule-card"), undefined);
  const scoped = createRegistry();
  sandbox.customElements = scoped;
  native.resolveWhenDefined("home-assistant");
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(typeof scoped.get("bosch-schedule-card"), "function");
  assert.equal(native.get("bosch-schedule-card"), undefined);
  assert.equal(sandbox.customCards.length, 1);
});

test("outside Home Assistant (demo) the card is defined at once", () => {
  const registry = createRegistry();
  runCard({ registry });
  assert.equal(typeof registry.get("bosch-schedule-card"), "function");
});

test("loading the file twice defines the card only once", () => {
  const registry = createRegistry();
  runCard({ registry });
  assert.doesNotThrow(() => runCard({ registry }));
  assert.equal(registry.definitions.size, 1);
});

test("parseTime and formatTime round-trip and reject malformed values", () => {
  assert.equal(h.parseTime("00:00"), 0);
  assert.equal(h.parseTime("23:45"), 1425);
  assert.equal(h.formatTime(1425), "23:45");
  for (const bad of ["24:00", "12:60", "1230", "", null, "ab:cd"]) assert.equal(h.parseTime(bad), null, bad);
});

test("parseTemperature accepts comma and dot", () => {
  assert.equal(h.parseTemperature("21,5"), 21.5);
  assert.equal(h.parseTemperature(" 21.5 "), 21.5);
  assert.equal(h.parseTemperature(19), 19);
  assert.equal(h.parseTemperature("abc"), null);
  assert.equal(h.parseTemperature(""), null);
});

test("a valid day has no problems", () => {
  assert.deepEqual(codes(day(["00:00", 17], ["06:15", 21.5], ["22:00", 5])), []);
});

test("validation mirrors the backend rules", () => {
  assert.deepEqual(codes([]), ["-1:empty"]);
  assert.deepEqual(codes(day(["00:15", 20])), ["0:first"]);
  assert.deepEqual(codes(day(["00:00", 20], ["06:10", 20])), ["1:raster"]);
  assert.deepEqual(codes(day(["00:00", 20], ["08:00", 20], ["07:00", 20])), ["2:order"]);
  assert.deepEqual(codes(day(["00:00", 20], ["08:00", 20], ["08:00", 20])), ["2:order"]);
  assert.deepEqual(codes(day(["00:00", 20], ["xx", 20])), ["1:time"]);
  assert.deepEqual(codes(day(["00:00", null])), ["0:temp_missing"]);
  assert.deepEqual(codes(day(["00:00", 4.5], ["01:00", 30.5])), ["0:temp_range", "1:temp_range"]);
  assert.deepEqual(codes(day(["00:00", 20.3])), ["0:temp_step"]);
  assert.deepEqual(codes(day(["00:00", 5], ["01:00", 30])), []);
});

test("problems carry the field for focusing and highlighting", () => {
  const [time, temp] = h.findDayProblems(day(["00:00", 20], ["06:10", 31]));
  assert.equal(time.field, "time");
  assert.equal(temp.field, "temperature");
});

test("stepTemperature moves by 0.5, snaps off-grid values and clamps", () => {
  assert.equal(h.stepTemperature(20, 1), 20.5);
  assert.equal(h.stepTemperature(20, -1), 19.5);
  assert.equal(h.stepTemperature(16.3, 1), 16.5);
  assert.equal(h.stepTemperature(16.3, -1), 16);
  assert.equal(h.stepTemperature(30, 1), 30);
  assert.equal(h.stepTemperature(5, -1), 5);
  assert.equal(h.stepTemperature(null, 1), 20.5);
});

test("findInsertSlot picks the middle of the largest gap on the raster", () => {
  assert.deepEqual(slot(day(["00:00", 17], ["06:00", 21], ["08:00", 17])), { index: 3, minutes: 960 });
  assert.deepEqual(slot(day(["00:00", 17])), { index: 1, minutes: 720 });
});

test("findInsertSlot returns null when every slot is taken", () => {
  const full = Array.from({ length: 96 }, (_, i) => ({ time: h.formatTime(i * 15), temperature: 20 }));
  assert.equal(h.findInsertSlot(full), null);
});

test("toSegments sorts, skips malformed points and ends at midnight", () => {
  const segments = h.toSegments(day(["00:00", 17], ["bad", 20], ["18:00", 21], ["06:00", 19]));
  assert.deepEqual(
    plain(segments.map((s) => [s.start, s.end, s.temperature])),
    [[0, 360, 17], [360, 1080, 19], [1080, 1440, 21]],
  );
});

test("periodEnd gives the next start or midnight", () => {
  const points = day(["00:00", 17], ["06:00", 21]);
  assert.equal(h.periodEnd(points, 0), 360);
  assert.equal(h.periodEnd(points, 1), 1440);
  assert.equal(h.periodEnd(day(["00:00", 17], ["bad", 21]), 0), null);
});

test("normalizeProfiles fills all seven days and converts temperatures", () => {
  const profiles = h.normalizeProfiles({ MONDAY: [{ time: "00:00", temperature: "21.5" }] });
  assert.equal(Object.keys(profiles).length, 7);
  assert.deepEqual(plain(profiles.MONDAY), [{ time: "00:00", temperature: 21.5 }]);
  assert.deepEqual(plain(profiles.SUNDAY), []);
});

test("segment text keeps at least 4.5:1 contrast at every allowed temperature", () => {
  const failures = [];
  for (let temp = 5; temp <= 30; temp += 0.5) {
    const color = h.temperatureColor(temp);
    const ratio = h.contrastRatio(color.rgb, color.fgRgb);
    if (ratio < 4.5) failures.push(`${temp} °C: ${ratio.toFixed(2)}`);
  }
  assert.deepEqual(failures, []);
});

test("numberLocale follows the Home Assistant number format setting", () => {
  assert.equal(h.numberLocale({ language: "de", number_format: "language" }), "de");
  assert.equal(h.numberLocale({ language: "de", number_format: "comma_decimal" }), "en-US");
  assert.equal(h.numberLocale({ language: "en", number_format: "decimal_comma" }), "de-DE");
  assert.equal(h.numberLocale({ language: "en", number_format: "system" }), undefined);
});

test("buildUpdateRequest sends the draft and the state it started from", () => {
  const request = plain(
    h.buildUpdateRequest({
      roomId: "hz_1",
      scheduleId: "abc",
      profiles: { SATURDAY: day(["00:00", 18], ["11:30", "21.5"]) },
      baseline: { SATURDAY: day(["00:00", 18], ["11:30", 22]) },
    }),
  );
  assert.equal(request.type, "bosch_shc_schedule/update");
  assert.equal(request.room_id, "hz_1");
  assert.equal(request.schedule_id, "abc");
  assert.deepEqual(request.profiles.SATURDAY, day(["00:00", 18], ["11:30", 21.5]));
  assert.deepEqual(request.expected_profiles.SATURDAY, day(["00:00", 18], ["11:30", 22]));
  assert.deepEqual(request.expected_profiles.MONDAY, []);
});

test("axisTicks marks every half hour with major strokes every 6 h", () => {
  const ticks = plain(h.axisTicks(30));
  assert.equal(ticks.length, 49);
  assert.deepEqual(ticks[0], { minutes: 0, percent: 0, level: "major" });
  assert.deepEqual(ticks[48], { minutes: 1440, percent: 100, level: "major" });
  const levels = (level) => ticks.filter((t) => t.level === level).map((t) => t.minutes / 60);
  assert.deepEqual(levels("major"), [0, 6, 12, 18, 24]);
  assert.equal(levels("hour").length, 20);
  assert.equal(levels("half").length, 24);
  assert.deepEqual(levels("quarter"), []);
});

test("axisTicks with a 15-minute step adds quarter strokes", () => {
  const ticks = plain(h.axisTicks(15));
  assert.equal(ticks.length, 97);
  assert.equal(ticks.filter((t) => t.level === "quarter").length, 48);
  assert.equal(ticks[1].level, "quarter");
  assert.equal(ticks[2].level, "half");
  assert.equal(ticks[4].level, "hour");
});

test("axisTicks rejects steps that do not divide an hour", () => {
  for (const bad of [0, -15, 7, 45, 90, 2.5, "30"]) assert.throws(() => h.axisTicks(bad), /tick step/, String(bad)); // sandbox errors fail instanceof
});

test("axisLabels labels every hour and flags the odd ones and the edges", () => {
  const labels = plain(h.axisLabels());
  assert.equal(labels.length, 25);
  assert.deepEqual(
    labels.filter((l) => !l.odd).map((l) => l.hour),
    [0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24],
  );
  assert.equal(labels[0].edge, "first");
  assert.equal(labels[24].edge, "last");
  assert.equal(labels[12].edge, null);
  assert.equal(labels[12].percent, 50);
});

test("overviewRooms keeps only rooms with schedules, in order", () => {
  const rooms = [
    { room_id: "hz_1", schedules: [{ id: "a" }] },
    { room_id: "hz_2", schedules: [] },
    { room_id: "hz_3", schedules: [{ id: "b" }] },
    { room_id: "hz_4" },
    null,
  ];
  assert.deepEqual(plain(h.overviewRooms(rooms)).map((r) => r.room_id), ["hz_1", "hz_3"]);
  assert.deepEqual(plain(h.overviewRooms(null)), []);
});

test("shownSchedule prefers the active schedule, else the first", () => {
  const schedules = [{ id: "a" }, { id: "b" }];
  assert.equal(h.shownSchedule({ active_schedule_id: "b", schedules }).id, "b");
  assert.equal(h.shownSchedule({ active_schedule_id: null, schedules }).id, "a");
  assert.equal(h.shownSchedule({ active_schedule_id: "gone", schedules }).id, "a");
  assert.equal(h.shownSchedule({ schedules: [] }), null);
});

test("validateConfig accepts the layouts and a sane tile width", () => {
  assert.deepEqual(plain(h.validateConfig({})), {});
  assert.deepEqual(plain(h.validateConfig({ layout: "overview", min_tile_width: 400 })), {
    layout: "overview",
    min_tile_width: 400,
  });
  assert.equal(h.validateConfig({ layout: "single", room: "hz_1" }).room, "hz_1");
});

test("validateConfig rejects unknown layouts and odd tile widths", () => {
  assert.throws(() => h.validateConfig(null), /Invalid configuration/);
  assert.throws(() => h.validateConfig({ layout: "grid" }), /'layout'/);
  for (const bad of [100, 2000, 360.5, "360"]) {
    assert.throws(() => h.validateConfig({ min_tile_width: bad }), /'min_tile_width'/, String(bad));
  }
  assert.throws(() => h.validateConfig({ room: 1 }), /'room'/);
});

test("normalizeExtraClimates accepts entity ids and objects", () => {
  assert.deepEqual(plain(h.normalizeExtraClimates(undefined)), []);
  assert.deepEqual(plain(h.normalizeExtraClimates(["climate.hallway", { entity: "climate.attic", name: "Attic" }])), [
    { entity: "climate.hallway", name: null, note: null },
    { entity: "climate.attic", name: "Attic", note: null },
  ]);
  assert.equal(h.normalizeExtraClimates([{ entity: "climate.a", note: "In the app" }])[0].note, "In the app");
});

test("normalizeExtraClimates rejects other domains and malformed entries", () => {
  assert.throws(() => h.normalizeExtraClimates("climate.hallway"), /must be a list/);
  for (const bad of ["sensor.hallway", "climate.", "climate.Hall Way", 3, {}, { entity: "climate.a", name: 3 }]) {
    assert.throws(() => h.normalizeExtraClimates([bad]), /'extra_climates' entry 1/, JSON.stringify(bad));
  }
  assert.throws(() => h.validateConfig({ extra_climates: ["light.x"] }), /'extra_climates'/);
});

test("areaNameOf uses the entity's area, else its device's", () => {
  const hass = {
    entities: {
      "climate.a": { area_id: "hall" },
      "climate.b": { device_id: "dev1" },
      "climate.c": { device_id: "dev2" },
    },
    devices: { dev1: { area_id: "attic" }, dev2: {} },
    areas: { hall: { name: "Hallway" }, attic: { name: "Attic" } },
  };
  assert.equal(h.areaNameOf(hass, "climate.a"), "Hallway");
  assert.equal(h.areaNameOf(hass, "climate.b"), "Attic");
  assert.equal(h.areaNameOf(hass, "climate.c"), null);
  assert.equal(h.areaNameOf(hass, "climate.unknown"), null);
  assert.equal(h.areaNameOf({}, "climate.a"), null);
});

test("climateTileData reads temperatures and mode from the state object", () => {
  const entry = { entity: "climate.hallway", name: null, note: null };
  const state = {
    state: "heat",
    attributes: { friendly_name: "Hallway thermostat", current_temperature: 19.5, temperature: "20" },
  };
  assert.deepEqual(plain(h.climateTileData(entry, state, "Hallway")), {
    entity: "climate.hallway",
    name: "Hallway",
    exists: true,
    available: true,
    current: 19.5,
    target: 20,
    mode: "heat",
    note: null,
  });
  assert.equal(h.climateTileData(entry, state, null).name, "Hallway thermostat");
  assert.equal(h.climateTileData({ ...entry, name: "Own name" }, state, "Hallway").name, "Own name");
});

test("climateTileData marks unavailable and missing entities", () => {
  const entry = { entity: "climate.hallway", name: null, note: null };
  const unavailable = plain(h.climateTileData(entry, { state: "unavailable", attributes: { temperature: 20 } }, null));
  assert.equal(unavailable.available, false);
  assert.equal(unavailable.exists, true);
  assert.equal(unavailable.target, null);
  const missing = plain(h.climateTileData(entry, undefined, null));
  assert.equal(missing.exists, false);
  assert.equal(missing.name, "climate.hallway");
});

test("thermostatEntityId links only climate entities Home Assistant knows", () => {
  const hass = { states: { "climate.room_a": { state: "auto" }, "sensor.room_a": { state: "1" } } };
  assert.equal(h.thermostatEntityId({ climate_entity_id: "climate.room_a" }, hass), "climate.room_a");
  assert.equal(h.thermostatEntityId({ climate_entity_id: "climate.gone" }, hass), null);
  assert.equal(h.thermostatEntityId({ climate_entity_id: "sensor.room_a" }, hass), null);
  assert.equal(h.thermostatEntityId({ climate_entity_id: null }, hass), null);
  assert.equal(h.thermostatEntityId({}, hass), null);
  assert.equal(h.thermostatEntityId({ climate_entity_id: "climate.room_a" }, undefined), null);
});
