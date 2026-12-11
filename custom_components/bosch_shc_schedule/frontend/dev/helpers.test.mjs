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
