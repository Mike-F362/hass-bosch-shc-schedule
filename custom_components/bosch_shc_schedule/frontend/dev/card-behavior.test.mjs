// Behavior tests for bosch-schedule-card.js: a card instance on a fake DOM
// with mocked timers and an in-memory backend (see card-sandbox.mjs).
// Run from the repository root:
//   node --test custom_components/bosch_shc_schedule/frontend/dev/card-behavior.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createBackend, day, loadHelpers, mountCard, plain, sampleRooms, wsError } from "./card-sandbox.mjs";

const MINUTE = 60000;
const count = (text, pattern) => (text.match(pattern) || []).length;

/** Open Monday of the selected schedule and change the second switch point. */
async function editMonday(h, temperature = "19.5") {
  await h.click("open-day", { day: "MONDAY" });
  await h.change("temperature", temperature, { index: "1" });
}

function disconnect(h, card = h.card) {
  card.isConnected = false;
  card.disconnectedCallback();
}

// ------------------------------------------------------- 5-minute raster

function roomsWithFiveMinutePoints(points) {
  const rooms = sampleRooms();
  rooms[0].schedules[0].profiles.MONDAY = points;
  return rooms;
}

test("a schedule with switch points on the 5-minute raster can be edited and saved", async (t) => {
  const points = day(["00:00", 17], ["06:05", 21], ["11:50", 18], ["21:35", 17]);
  const h = await mountCard(t, { backend: createBackend(roomsWithFiveMinutePoints(points)) });

  await editMonday(h, "20.5");
  assert.doesNotMatch(h.html(), /raster/);
  await h.click("save");

  assert.equal(h.backend.count("update"), 1);
  assert.deepEqual(h.backend.last("update").profiles.MONDAY[1], { time: "06:05", temperature: 20.5 });
  assert.equal(h.notice().kind, "success");
});

test("the minute picker offers steps of five", async (t) => {
  const points = day(["00:00", 17], ["06:05", 21]);
  const h = await mountCard(t, { backend: createBackend(roomsWithFiveMinutePoints(points)) });

  await h.click("open-day", { day: "MONDAY" });

  const minuteSelect = /<select name="minute-1"[^>]*>(.*?)<\/select>/s.exec(h.html())[1];
  assert.equal(count(minuteSelect, /<option /g), 12);
  assert.match(minuteSelect, /<option value="5" selected>05<\/option>/);
  assert.match(minuteSelect, /<option value="55">55<\/option>/);
});

test("a time off the 5-minute raster is named in the card's language", async (t) => {
  const points = day(["00:00", 17], ["06:07", 21]);
  const h = await mountCard(t, { backend: createBackend(roomsWithFiveMinutePoints(points)), language: "de" });

  await editMonday(h, "20");
  await h.click("save");

  assert.equal(h.backend.count("update"), 0);
  assert.match(h.html(), /06:07 liegt nicht im 5-Minuten-Raster/);
});

test("the axis of the editor keeps strokes every 15 minutes", async (t) => {
  const h = await mountCard(t);

  assert.equal(count(h.html(), /class="tk /g), 97);
});

// ------------------------------------------- rendering under the user's hands

test("a notice timing out does not replace a field that holds uncommitted text", async (t) => {
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  await h.change("copy-target", true, { day: "TUESDAY" });
  await h.click("copy");
  assert.match(h.html(), /Copied to Tu/);

  const field = h.focusTextField("19,5", "21.0");
  const before = h.renders();
  await h.tick(5000);
  assert.equal(h.renders(), before, "rendered although the user was typing");

  // Leaving the field without a change event (text typed back) catches up.
  h.root.activeElement = null;
  h.root.fire("focusout", { target: field });
  await h.tick();
  assert.equal(h.renders(), before + 1);
  assert.doesNotMatch(h.html(), /Copied to Tu/);
});

test("a held-back render catches up even when no focus event comes", async (t) => {
  // A browser window without system focus fires no focusout.
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  await h.change("copy-target", true, { day: "TUESDAY" });
  await h.click("copy");
  h.focusTextField("19,5", "21.0");
  const before = h.renders();
  await h.tick(5000);
  assert.equal(h.renders(), before);

  h.root.activeElement = null;
  await h.tick(500);

  assert.equal(h.renders(), before + 1);
});

test("committing the field after a held-back render renders at once", async (t) => {
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  await h.change("copy-target", true, { day: "TUESDAY" });
  await h.click("copy");
  const field = h.focusTextField("19,5", "21.0");
  await h.tick(4100);
  const before = h.renders();

  h.root.fire("change", { target: field });
  await h.tick(); // no time passes: the slower re-check must not be what renders

  assert.equal(h.renders(), before + 1);
  assert.doesNotMatch(h.html(), /Copied to Tu/);
});

test("an opened select holds background renders back, but not for ever", async (t) => {
  const h = await mountCard(t);
  await h.tick(5 * 60000 - 1000);
  h.root.fire("pointerdown", { target: h.element({ action: "select-schedule" }, { tagName: "SELECT" }), button: 0 });
  const before = h.renders();

  h.backend.rooms[0].current_temperature = 23;
  await h.tick(1000);
  assert.equal(h.backend.count("rooms"), 2);
  assert.equal(h.renders(), before, "rendered while the list was open");

  await h.tick(30000);
  assert.equal(h.renders(), before + 1);
});

test("committing the field renders at once and keeps the typed value", async (t) => {
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  const field = h.focusTextField("19,5", "21.0");
  const before = h.renders();

  h.root.fire("change", { target: field });
  await h.tick();

  assert.equal(h.renders(), before + 1);
  assert.match(h.html(), /name="temperature-1"[^>]*value="19.5"/);
});

test("a thermostat outside the controller changing does not replace the field", async (t) => {
  const states = { "climate.other": { state: "heat", attributes: { temperature: 20 } } };
  const h = await mountCard(t, { config: { layout: "overview", extra_climates: ["climate.other"] }, states });
  await h.click("open-tile", { room: "hz_1", day: "MONDAY" });
  h.focusTextField("19,5", "21.0");
  const before = h.renders();

  h.setHass({ states: { "climate.other": { state: "heat", attributes: { temperature: 21 } } } });
  await h.tick();

  assert.equal(h.renders(), before);
});

test("a finished reload does not replace the field", async (t) => {
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  await h.tick(11000);
  h.focusTextField("19,5", "21.0");
  const before = h.renders();

  h.backend.rooms[1].current_temperature = 22;
  h.setVisibility("hidden");
  h.setVisibility("visible");
  await h.tick();

  assert.equal(h.backend.count("rooms"), 2);
  assert.equal(h.renders(), before);
});

test("a pressed pointer holds the render back until it is released", async (t) => {
  // Typing a temperature and pressing Save: the change event of the field
  // must not replace the button between pointer down and up, or the click is lost.
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  const field = h.focusTextField("19,5", "21.0");
  const before = h.renders();

  h.root.fire("pointerdown", { target: h.element({ action: "save" }), button: 0, pointerType: "mouse" });
  h.root.fire("change", { target: field });
  await h.tick();
  assert.equal(h.renders(), before, "rendered while the pointer was down");

  h.env.windowTarget.fire("pointerup", {});
  await h.tick();
  assert.equal(h.renders(), before + 1);
});

test("shouldDeferRender decides between render now and later", () => {
  const { helpers } = loadHelpers();
  const idle = { forced: false, pointerDown: false, pendingText: false, selectOpen: false };
  assert.equal(helpers.shouldDeferRender(idle), false);
  assert.equal(helpers.shouldDeferRender({ ...idle, pendingText: true }), true);
  assert.equal(helpers.shouldDeferRender({ ...idle, selectOpen: true }), true);
  // After a user action the card has to show its result ...
  assert.equal(helpers.shouldDeferRender({ ...idle, forced: true, pendingText: true }), false);
  assert.equal(helpers.shouldDeferRender({ ...idle, forced: true, selectOpen: true }), false);
  // ... but never between pointer down and up.
  assert.equal(helpers.shouldDeferRender({ ...idle, forced: true, pointerDown: true }), true);
  assert.equal(helpers.shouldDeferRender({ ...idle, pointerDown: true }), true);
});

// ------------------------------------------------------------ staying current

const ENTITIES = {
  "select.hz_1_heating_schedule": { platform: "bosch_shc_schedule" },
  "sensor.hz_1_next_change": { platform: "bosch_shc_schedule" },
  "climate.other": { platform: "other_integration" },
};
const STATES = {
  "select.hz_1_heating_schedule": { state: "Plan A" },
  "sensor.hz_1_next_change": { state: "2026-01-05T16:00:00+00:00" },
  "climate.other": { state: "heat" },
};

test("integrationEntityIds finds the entities by platform, whatever their ids", () => {
  const { helpers } = loadHelpers();
  const entities = { ...ENTITIES, "select.renamed_by_the_user": { platform: "bosch_shc_schedule" } };
  assert.deepEqual(plain(helpers.integrationEntityIds(entities)), [
    "select.hz_1_heating_schedule",
    "select.renamed_by_the_user",
    "sensor.hz_1_next_change",
  ]);
  assert.deepEqual(plain(helpers.integrationEntityIds(undefined)), []);
});

test("a state change of an entity of the integration reloads the rooms", async (t) => {
  const h = await mountCard(t, { entities: ENTITIES, states: STATES });
  await h.tick(20000);
  assert.equal(h.backend.count("rooms"), 1);

  h.backend.rooms[0].active_schedule_id = "s2";
  h.setHass({ states: { ...STATES, "select.hz_1_heating_schedule": { state: "Plan B" } } });
  await h.tick(1000);

  assert.equal(h.backend.count("rooms"), 2);
  assert.match(h.html(), /Active schedule: <strong>Plan B<\/strong>/);
});

test("reloads after entity changes keep the minimum distance", async (t) => {
  const h = await mountCard(t, { entities: ENTITIES, states: STATES });

  h.setHass({ states: { ...STATES, "select.hz_1_heating_schedule": { state: "Plan B" } } });
  h.setHass({ states: { ...STATES, "sensor.hz_1_next_change": { state: "2026-01-05T18:00:00+00:00" } } });
  await h.tick(5000);
  assert.equal(h.backend.count("rooms"), 1);

  await h.tick(5000);
  assert.equal(h.backend.count("rooms"), 2);
});

test("a state change of a foreign entity does not reload", async (t) => {
  const h = await mountCard(t, { entities: ENTITIES, states: STATES });
  await h.tick(20000);

  h.setHass({ states: { ...STATES, "climate.other": { state: "off" } } });
  await h.tick(20000);

  assert.equal(h.backend.count("rooms"), 1);
});

test("the hass setter neither renders nor loads when nothing of the card changed", async (t) => {
  const h = await mountCard(t, { entities: ENTITIES, states: STATES });
  const before = h.renders();

  for (let i = 0; i < 50; i++) h.setHass({ states: { ...STATES, "climate.other": { state: `mode ${i}` } } });
  await h.tick();

  assert.equal(h.renders(), before);
  assert.equal(h.backend.count("rooms"), 1);
});

test("reloads every five minutes while attached and visible", async (t) => {
  const h = await mountCard(t);
  h.backend.rooms[0].current_temperature = 23;

  await h.tick(5 * MINUTE - 1000);
  assert.equal(h.backend.count("rooms"), 1);
  await h.tick(1000);
  assert.equal(h.backend.count("rooms"), 2);
  assert.match(h.html(), /Now: <strong>23\.0/);

  await h.tick(5 * MINUTE);
  assert.equal(h.backend.count("rooms"), 3);
});

test("a hidden tab does not reload; becoming visible catches up", async (t) => {
  const h = await mountCard(t);

  h.setVisibility("hidden");
  await h.tick(20 * MINUTE);
  assert.equal(h.backend.count("rooms"), 1);

  h.setVisibility("visible");
  await h.tick();
  assert.equal(h.backend.count("rooms"), 2);
});

test("a failed load is repeated after 30 s, 60 s and then every 5 minutes", async (t) => {
  const backend = createBackend();
  backend.fail.rooms = wsError("not_loaded", "Bosch SHC Schedules is not loaded.");
  const h = await mountCard(t, { backend });
  assert.equal(backend.count("rooms"), 1);
  assert.match(h.html(), /Could not load the heating schedules/);
  assert.match(h.html(), /data-action="reload"/);

  await h.tick(29000);
  assert.equal(backend.count("rooms"), 1);
  await h.tick(1000);
  assert.equal(backend.count("rooms"), 2);
  await h.tick(60000);
  assert.equal(backend.count("rooms"), 3);
  await h.tick(5 * MINUTE - 1000);
  assert.equal(backend.count("rooms"), 3);

  delete backend.fail.rooms;
  await h.tick(1000);
  assert.equal(backend.count("rooms"), 4);
  assert.match(h.html(), /Room 1/);
  assert.doesNotMatch(h.html(), /Could not load/);

  await h.tick(5 * MINUTE);
  assert.equal(backend.count("rooms"), 5);
});

test("nextLoadDelay backs off after failures", () => {
  const { helpers } = loadHelpers();
  assert.deepEqual(
    [0, 1, 2, 3, 10].map((failures) => helpers.nextLoadDelay(failures)),
    [5 * MINUTE, 30000, 60000, 5 * MINUTE, 5 * MINUTE],
  );
});

test("unsaved changes survive every automatic reload", async (t) => {
  const h = await mountCard(t, { entities: ENTITIES, states: STATES });
  await editMonday(h);

  await h.tick(5 * MINUTE);
  h.setHass({ states: { ...STATES, "select.hz_1_heating_schedule": { state: "Plan B" } } });
  await h.tick(10000);

  assert.equal(h.backend.count("rooms"), 3);
  assert.match(h.html(), /Unsaved changes/);
  assert.match(h.html(), /name="temperature-1"[^>]*value="19.5"/);
});

test("a schedule vanishing under unsaved changes is reported, not dropped silently", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);

  h.backend.rooms[0].schedules.shift();
  h.backend.rooms[0].active_schedule_id = "s2";
  await h.tick(5 * MINUTE);

  assert.equal(h.notice().kind, "error");
  assert.match(h.notice().text, /no longer exists/);
});

// ------------------------------------------- conflict and unconfirmed write

test("a conflict offers reload and overwrite instead of a retry", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  h.backend.schedule("hz_1", "s1").profiles.MONDAY[0].temperature = 16; // changed elsewhere

  await h.click("save");

  assert.match(h.html(), /changed elsewhere/);
  assert.match(h.html(), /data-action="conflict-reload"/);
  assert.match(h.html(), /data-action="conflict-overwrite"/);
  assert.doesNotMatch(h.html(), /data-action="save"/);
  assert.doesNotMatch(h.html(), /try again/i);
  assert.match(h.html(), /name="temperature-1"[^>]*value="19.5"/, "the draft is kept");
});

test("overwriting after a conflict asks first and sends no expected state", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  h.backend.schedule("hz_1", "s1").profiles.MONDAY[0].temperature = 16;
  await h.click("save");

  await h.click("conflict-overwrite");
  assert.equal(h.backend.count("update"), 1);
  assert.match(h.html(), /Overwrite the schedule/);
  await h.click("conflict-cancel");
  assert.match(h.html(), /data-action="conflict-overwrite"/);
  await h.click("conflict-overwrite");
  await h.click("conflict-overwrite-yes");

  const request = h.backend.last("update");
  assert.equal("expected_profiles" in request, false);
  assert.equal(h.backend.schedule("hz_1", "s1").profiles.MONDAY[1].temperature, 19.5);
  assert.equal(h.backend.schedule("hz_1", "s1").profiles.MONDAY[0].temperature, 17);
  assert.equal(h.notice().kind, "success");
  assert.doesNotMatch(h.html(), /Unsaved changes/);
});

test("reloading after a conflict asks first, then shows the controller's state", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  h.backend.schedule("hz_1", "s1").profiles.MONDAY[0].temperature = 16;
  await h.click("save");
  const loads = h.backend.count("rooms");

  await h.click("conflict-reload");
  assert.match(h.html(), /Discard your changes/);
  assert.equal(h.backend.count("rooms"), loads);
  await h.click("conflict-reload-yes");

  assert.equal(h.backend.count("rooms"), loads + 1);
  assert.doesNotMatch(h.html(), /Unsaved changes/);
  assert.match(h.html(), /name="temperature-0"[^>]*value="16.0"/);
  assert.match(h.html(), /name="temperature-1"[^>]*value="21.0"/);
});

/** The controller took the write, but the answer was an error (re-read failed). */
function failAfterWriting(backend) {
  backend.fail.update = (message) => {
    backend.schedule(message.room_id, message.schedule_id).profiles = plain(message.profiles);
    return wsError("write_failed", "Writing to the controller failed: timeout", { error: "timeout" });
  };
}

test("a write error counts as saved when the controller holds the changes", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  failAfterWriting(h.backend);

  await h.click("save");

  assert.equal(h.notice().kind, "success");
  assert.match(h.notice().text, /Schedule saved/);
  assert.doesNotMatch(h.html(), /Unsaved changes/);
});

test("a write error that left the controller unchanged keeps the draft and promises nothing", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  h.backend.fail.update = wsError("write_failed", "Writing to the controller failed: timeout", { error: "timeout" });

  await h.click("save");

  assert.equal(h.notice().kind, "error");
  assert.match(h.notice().text, /did not confirm/);
  assert.match(h.notice().text, /unclear/);
  assert.doesNotMatch(h.notice().text, /try again/i);
  assert.match(h.html(), /Unsaved changes/);
  assert.match(h.html(), /data-action="save"/);
});

test("a write that shows up later is reported as saved", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  const draft = plain(h.backend.schedule("hz_1", "s1").profiles);
  draft.MONDAY[1].temperature = 19.5;
  h.backend.fail.update = wsError("write_failed", "Writing to the controller failed: timeout", { error: "timeout" });
  await h.click("save");

  // Home Assistant learns only with its next poll what the controller holds.
  h.backend.schedule("hz_1", "s1").profiles = draft;
  await h.tick(5 * MINUTE);

  assert.equal(h.notice().kind, "success");
  assert.match(h.notice().text, /after all/);
  assert.doesNotMatch(h.html(), /Unsaved changes/);
});

test("saving again after an unconfirmed write that arrived does not end in a conflict", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  // The write arrives, but the reload right after it still shows the old state.
  const stale = plain(h.backend.rooms);
  let controller = null;
  h.backend.fail.update = (message) => {
    controller = plain(message.profiles);
    return wsError("write_failed", "Writing to the controller failed: timeout", { error: "timeout" });
  };
  await h.click("save");
  assert.match(h.html(), /Unsaved changes/);

  // Second attempt: the server compares with the fresh state and reports a conflict.
  h.backend.rooms = stale;
  h.backend.fail.update = () => {
    h.backend.schedule("hz_1", "s1").profiles = controller;
    return wsError("schedule_changed", "The heating schedule was changed in the meantime.", { error: "s1" });
  };
  await h.click("save");

  assert.equal(h.notice().kind, "success");
  assert.doesNotMatch(h.html(), /data-action="conflict-overwrite"/);
  assert.doesNotMatch(h.html(), /Unsaved changes/);
});

test("an activation error counts as done when the schedule is active", async (t) => {
  const h = await mountCard(t);
  await h.change("select-schedule", "s2");
  h.backend.fail.activate = (message) => {
    h.backend.rooms[0].active_schedule_id = message.schedule_id;
    return wsError("write_failed", "Writing to the controller failed: timeout", { error: "timeout" });
  };

  await h.click("activate");
  await h.click("activate-yes");

  assert.equal(h.notice().kind, "success");
  assert.match(h.notice().text, /Plan B/);
});

// ------------------------------------------------- errors in the card's language

const BACKEND_ERROR_CODES = [
  "not_loaded",
  "room_not_found",
  "schedule_not_found",
  "schedule_read_only",
  "invalid_schedule",
  "schedule_changed",
  "backup_not_found",
  "backup_failed",
  "write_failed",
  "no_room",
  "one_room_only",
];

test("every error code of the backend has a text in both languages", () => {
  const { helpers } = loadHelpers();
  for (const language of ["en", "de"]) {
    for (const code of BACKEND_ERROR_CODES) {
      const text = helpers.errorText({ code, message: "RAW SERVER TEXT" }, language);
      assert.doesNotMatch(text, /RAW SERVER TEXT/, `${language}/${code}`);
      assert.ok(text.length > 10, `${language}/${code}`);
    }
  }
  assert.notEqual(
    helpers.errorText({ code: "write_failed", message: "x" }, "de"),
    helpers.errorText({ code: "write_failed", message: "x" }, "en"),
  );
});

test("errorText falls back to the server's message and adds details", () => {
  const { helpers } = loadHelpers();
  assert.equal(helpers.errorText({ code: "brand_new_code", message: "Strange failure" }, "de"), "Strange failure.");
  assert.equal(helpers.errorText(new Error("Lost connection"), "de"), "Lost connection.");
  assert.equal(helpers.errorText("plain text", "en"), "plain text.");
  assert.equal(
    helpers.errorText(wsError("backup_failed", "ignored", { error: "disk full" }), "de"),
    "Es wurde nichts geschrieben, weil die Sicherung vor dem Schreiben fehlgeschlagen ist. (disk full)",
  );
});

test("a German card reports a failed save in German", async (t) => {
  const h = await mountCard(t, { language: "de" });
  await editMonday(h, "19,5");
  h.backend.fail.update = wsError("backup_failed", "Nothing was written because the backup failed: disk full", {
    error: "disk full",
  });

  await h.click("save");

  assert.equal(h.notice().kind, "error");
  assert.match(h.notice().text, /Speichern fehlgeschlagen/);
  assert.match(h.notice().text, /Sicherung/);
  assert.match(h.notice().text, /\(disk full\)/);
  assert.doesNotMatch(h.notice().text, /Nothing was written/);
  assert.doesNotMatch(h.notice().text, /versuche es erneut/);
});

test("a German card reports a failed load in German", async (t) => {
  const backend = createBackend();
  backend.fail.rooms = wsError("not_loaded", "Bosch SHC Schedules is not loaded.");
  const h = await mountCard(t, { backend, language: "de" });

  assert.match(h.html(), /nicht geladen/);
  assert.doesNotMatch(h.html(), /is not loaded/);
});

test("both languages have the same texts", () => {
  const { helpers } = loadHelpers();
  const { en, de } = plain(helpers.STRINGS);
  assert.deepEqual(Object.keys(de).sort(), Object.keys(en).sort());
  for (const [key, value] of [...Object.entries(en), ...Object.entries(de)]) assert.ok(value.length > 0, key);
});

// ------------------------------------------------------ the card's own rules

test("detaching the card stops its timers", async (t) => {
  const h = await mountCard(t);
  await h.click("open-day", { day: "MONDAY" });
  await h.change("copy-target", true, { day: "TUESDAY" });
  await h.click("copy");
  const renders = h.renders();

  disconnect(h);
  await h.tick(20 * MINUTE);

  assert.equal(h.renders(), renders);
  assert.equal(h.backend.count("rooms"), 1);
  assert.equal(h.env.document.listenerCount("visibilitychange"), 0);
  assert.equal(h.env.windowTarget.listenerCount("beforeunload"), 0);
  assert.equal(h.env.windowTarget.listenerCount("pointerup"), 0);
});

test("re-attaching the card renders and reloads again", async (t) => {
  const h = await mountCard(t);
  disconnect(h);
  await h.tick(20 * MINUTE);
  const renders = h.renders();

  h.card.isConnected = true;
  h.card.connectedCallback();
  await h.tick();

  assert.ok(h.renders() > renders);
  assert.equal(h.backend.count("rooms"), 2);
});

test("the day rows of a closed tile are buttons", async (t) => {
  const h = await mountCard(t, { config: { layout: "overview" } });

  assert.equal(count(h.html(), /<button type="button" class="day-row[^"]*" data-action="open-tile"/g), 14);
  assert.doesNotMatch(h.html(), /<div class="day-row/);
});

test("a thermostat tile is opened by its button, not by a clickable section", async (t) => {
  const states = { "climate.other": { state: "heat", attributes: { temperature: 20 } } };
  const h = await mountCard(t, { config: { layout: "overview", extra_climates: ["climate.other"] }, states });

  assert.doesNotMatch(h.html(), /<section[^>]*data-action/);
  assert.match(h.html(), /<button[^>]*data-action="more-info"[^>]*data-entity="climate.other"/);
});

// ------------------------------------------- drafts and re-created cards

test("unsaved changes come back when Lovelace creates the card anew", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);

  disconnect(h);
  const second = await h.create();
  const html = second.shadowRoot.content.html;

  assert.match(html, /Unsaved changes/);
  assert.match(html, /name="temperature-1"[^>]*value="19.5"/);
  assert.equal(second._notice.kind, "info");
  assert.match(second._notice.text, /restored/);
  assert.match(second._notice.text, /Plan A/);
});

test("restored changes are saved against the state they started from", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  disconnect(h);
  const second = await h.create();
  h.card = second;
  h.root = second.shadowRoot;

  await h.click("save");

  assert.equal(h.backend.last("update").expected_profiles.MONDAY[1].temperature, 21);
  assert.equal(h.backend.schedule("hz_1", "s1").profiles.MONDAY[1].temperature, 19.5);
});

test("a draft is restored once and only to a card with the same configuration", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  disconnect(h);

  const other = await h.create({ title: "Another card" });
  assert.doesNotMatch(other.shadowRoot.content.html, /Unsaved changes/);
  const second = await h.create();
  assert.match(second.shadowRoot.content.html, /Unsaved changes/);
  const third = await h.create();
  assert.doesNotMatch(third.shadowRoot.content.html, /Unsaved changes/);
});

test("a card that comes back itself keeps its draft and leaves none behind", async (t) => {
  const h = await mountCard(t);
  await editMonday(h);
  disconnect(h);

  h.card.isConnected = true;
  h.card.connectedCallback();
  await h.tick();
  assert.match(h.html(), /Unsaved changes/);
  await h.click("save");
  disconnect(h);

  const second = await h.create();
  assert.doesNotMatch(second.shadowRoot.content.html, /Unsaved changes/);
});

test("in the overview a restored draft opens its tile again", async (t) => {
  const h = await mountCard(t, { config: { layout: "overview" } });
  await h.click("open-tile", { room: "hz_2", day: "MONDAY" });
  await h.change("temperature", "21", { index: "1" });
  disconnect(h);

  const second = await h.create();
  const html = second.shadowRoot.content.html;

  assert.match(html, /class="tile expanded"/);
  assert.match(html, /Unsaved changes/);
  assert.match(html, /name="temperature-1"[^>]*value="21.0"/);
});
