// Test support for bosch-schedule-card.js: runs the card file in a node:vm
// sandbox, either with just enough stubs to register it (pure helpers) or
// with a small fake DOM that lets a test drive a card instance. No browser.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const CARD_SOURCE = readFileSync(fileURLToPath(new URL("../bosch-schedule-card.js", import.meta.url)), "utf8");
const CARD_TYPE = "bosch-schedule-card";

/** Minimal custom element registry; whenDefined resolves via resolveWhenDefined(). */
export function createRegistry() {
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

/** Something events can be added to, removed from and fired on. */
class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, listener) {
    if (!this.listeners.has(type)) this.listeners.set(type, new Set());
    this.listeners.get(type).add(listener);
  }

  removeEventListener(type, listener) {
    this.listeners.get(type)?.delete(listener);
  }

  fire(type, event = {}) {
    for (const listener of [...(this.listeners.get(type) || [])]) listener({ type, ...event });
  }

  listenerCount(type) {
    return this.listeners.get(type)?.size || 0;
  }
}

/** The `.card` element: remembers the markup and counts how often it was replaced. */
class FakeContent {
  constructor() {
    this.html = "";
    this.renders = 0;
  }

  set innerHTML(value) {
    this.html = value;
    this.renders += 1;
  }

  get innerHTML() {
    return this.html;
  }

  querySelector() {
    return null;
  }
}

class FakeShadowRoot extends FakeEventTarget {
  constructor() {
    super();
    this.activeElement = null;
    this.innerHTML = "";
    this.content = new FakeContent();
    this.haCard = { classList: { toggle() {} } };
    this.liveRegion = { textContent: "" };
  }

  querySelector(selector) {
    if (selector === ".card") return this.content;
    if (selector === "ha-card") return this.haCard;
    if (selector === "[aria-live]") return this.liveRegion;
    return null;
  }
}

class FakeHTMLElement {
  constructor() {
    this.isConnected = false;
    this.dispatched = [];
  }

  attachShadow() {
    this.shadowRoot = new FakeShadowRoot();
    return this.shadowRoot;
  }

  dispatchEvent(event) {
    this.dispatched.push(event);
    return true;
  }
}

/**
 * Run the card file in a sandbox. Timers and the clock are looked up in the
 * test's realm at call time, so node's mock timers drive the card.
 */
export function runCard({ registry = createRegistry(), isHomeAssistantPage = false } = {}) {
  const documentTarget = new FakeEventTarget();
  const windowTarget = new FakeEventTarget();
  const document = Object.assign(documentTarget, {
    documentElement: { lang: "en" },
    visibilityState: "visible",
    querySelector: (selector) => (isHomeAssistantPage && selector === "home-assistant" ? {} : null),
  });
  const sandbox = {
    HTMLElement: FakeHTMLElement,
    customElements: registry,
    document,
    navigator: { language: "en" },
    console: { info() {} },
    Intl,
    CSS: { escape: (value) => String(value) },
    CustomEvent: class {
      constructor(type, init) {
        Object.assign(this, { type }, init);
      }
    },
    setTimeout: (callback, delay) => setTimeout(callback, delay),
    clearTimeout: (handle) => clearTimeout(handle),
    addEventListener: (type, listener) => windowTarget.addEventListener(type, listener),
    removeEventListener: (type, listener) => windowTarget.removeEventListener(type, listener),
  };
  Object.defineProperty(sandbox, "Date", { get: () => Date, enumerable: true, configurable: true });
  sandbox.window = sandbox;
  vm.runInNewContext(CARD_SOURCE, sandbox);
  return Object.assign(sandbox, { windowTarget });
}

export function loadHelpers() {
  const registry = createRegistry();
  const sandbox = runCard({ registry });
  return { helpers: registry.get(CARD_TYPE).helpers, customCards: sandbox.customCards };
}

/** Objects from the sandbox have foreign prototypes; compare plain copies. */
export const plain = (value) => JSON.parse(JSON.stringify(value));

export const DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"];

export const day = (...pairs) => pairs.map(([time, temperature]) => ({ time, temperature }));

export const week = (points) => Object.fromEntries(DAYS.map((name) => [name, plain(points)]));

/** Two made-up rooms; hz_1 has an active, an inactive and a predefined schedule. */
export function sampleRooms() {
  return [
    {
      room_id: "hz_1",
      name: "Room 1",
      active_schedule_id: "s1",
      has_free_slots: true,
      next_change: null,
      setpoint_temperature: 20,
      current_temperature: 19.5,
      climate_entity_id: null,
      schedules: [
        { id: "s1", name: "Plan A", type: "CUSTOM", profiles: week(day(["00:00", 17], ["06:00", 21], ["22:00", 17])) },
        { id: "s2", name: "Plan B", type: "CUSTOM", profiles: week(day(["00:00", 15])) },
        { id: "sys", name: "System", type: "SYSTEM", profiles: week(day(["00:00", 18])) },
      ],
    },
    {
      room_id: "hz_2",
      name: "Room 2",
      active_schedule_id: "t1",
      has_free_slots: true,
      next_change: null,
      setpoint_temperature: 18,
      current_temperature: 18.5,
      climate_entity_id: null,
      schedules: [{ id: "t1", name: "Plan C", type: "CUSTOM", profiles: week(day(["00:00", 16], ["07:00", 20])) }],
    },
  ];
}

/** Error as Home Assistant's websocket client rejects with it. */
export function wsError(code, message, placeholders) {
  const error = { code, message };
  if (placeholders) {
    Object.assign(error, {
      translation_key: code,
      translation_domain: "bosch_shc_schedule",
      translation_placeholders: placeholders,
    });
  }
  return error;
}

/** In-memory backend behind callWS; `fail` maps a command type to the error it rejects with. */
export function createBackend(rooms = sampleRooms()) {
  const backend = {
    rooms,
    calls: [],
    fail: {},
    count: (type) => backend.calls.filter((call) => call.type === `bosch_shc_schedule/${type}`).length,
    last: (type) => backend.calls.filter((call) => call.type === `bosch_shc_schedule/${type}`).at(-1),
    schedule: (roomId, scheduleId) =>
      backend.rooms.find((room) => room.room_id === roomId).schedules.find((schedule) => schedule.id === scheduleId),
    async callWS(message) {
      backend.calls.push(plain(message));
      const failure = backend.fail[message.type.split("/")[1]];
      if (failure) throw typeof failure === "function" ? failure(message) : failure;
      const room = backend.rooms.find((item) => item.room_id === message.room_id);
      switch (message.type) {
        case "bosch_shc_schedule/rooms":
          return plain(backend.rooms);
        case "bosch_shc_schedule/update": {
          const schedule = room.schedules.find((item) => item.id === message.schedule_id);
          const expected = message.expected_profiles;
          if (expected && JSON.stringify(expected) !== JSON.stringify(schedule.profiles)) {
            throw wsError("schedule_changed", "The heating schedule was changed in the meantime.", { error: "s1" });
          }
          schedule.profiles = plain(message.profiles);
          return plain(room);
        }
        case "bosch_shc_schedule/activate":
          room.active_schedule_id = message.schedule_id;
          return plain(room);
        default:
          throw wsError("unknown_command", "Unknown command.");
      }
    },
  };
  return backend;
}

/** Let promise chains of the card settle (setImmediate is never mocked here). */
export const settle = () => new Promise((resolve) => setImmediate(resolve));

/**
 * A card instance on the fake DOM with mocked timers. `t` is the node:test
 * context; the returned helpers act like a user and inspect the result.
 */
export async function mountCard(t, { config = {}, backend = createBackend(), admin = true, language = "en", states = {}, entities = {} } = {}) {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now: Date.UTC(2026, 0, 5, 10, 0, 0) });
  const registry = createRegistry();
  const env = runCard({ registry });
  const Card = registry.get(CARD_TYPE);

  const harness = {
    env,
    backend,
    Card,
    hass: null,
    /** Advance the mocked clock and let the card react. */
    async tick(ms = 0) {
      t.mock.timers.tick(ms);
      await settle();
      t.mock.timers.tick(0);
      await settle();
    },
    /** A new card element with the current hass, attached and loaded. */
    async create(cardConfig = config) {
      const card = new Card();
      card.setConfig(cardConfig);
      card.hass = harness.hass;
      card.isConnected = true;
      card.connectedCallback();
      await harness.tick();
      return card;
    },
    /** Hand the card a new hass object, as Home Assistant does on every state change. */
    setHass(patch = {}) {
      harness.hass = { ...harness.hass, ...patch };
      harness.card.hass = harness.hass;
    },
    element(dataset = {}, extra = {}) {
      const element = { dataset, disabled: false, tagName: "BUTTON", ...extra };
      element.closest = () => element;
      return element;
    },
    async click(action, dataset = {}) {
      harness.root.fire("click", { target: harness.element({ action, ...dataset }) });
      await harness.tick();
    },
    async change(action, value, dataset = {}) {
      const target = harness.element({ action, ...dataset }, { value, checked: value === true, tagName: "INPUT" });
      harness.root.fire("change", { target });
      await harness.tick();
    },
    /** Put the focus into a text field that shows `rendered` and now holds `value`. */
    focusTextField(value, rendered, dataset = { action: "temperature", index: "1", focus: "temp-1" }) {
      const field = harness.element(dataset, { tagName: "INPUT", type: "text", value, defaultValue: rendered });
      harness.root.activeElement = field;
      return field;
    },
    html: () => harness.root.content.html,
    renders: () => harness.root.content.renders,
    notice: () => harness.card._notice,
    setVisibility(state) {
      env.document.visibilityState = state;
      env.document.fire("visibilitychange");
    },
  };
  harness.hass = {
    user: { is_admin: admin },
    language,
    locale: { language, number_format: "language", time_format: "language" },
    states,
    entities,
    devices: {},
    areas: {},
    callWS: (message) => backend.callWS(message),
  };
  harness.card = await harness.create();
  harness.root = harness.card.shadowRoot;
  return harness;
}
