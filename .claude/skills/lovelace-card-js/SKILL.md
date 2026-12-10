---
name: lovelace-card-js
description: JavaScript für Lovelace-Karten und andere Frontend-Teile von HA-Custom-Integrationen (Vanilla Web Components ohne Build, hass-Setter, setConfig, callWS, Shadow DOM, Rendering, Escaping, Barrierefreiheit, Tests). Verwenden beim Schreiben, Ändern oder Reviewen von *.js unter custom_components/*/frontend/.
---

# JavaScript für Lovelace-Karten

Vorbild ist `custom_components/bosch_shc_schedule/frontend/bosch-schedule-card.js`. Für das Aussehen gilt der Skill `lovelace-card-css`. Ergänzend (falls verfügbar): `web-design-guidelines` für UI-/a11y-Reviews.

## Rahmen

- **Eine Datei, kein Build-Schritt, keine externen Imports/CDNs.** Die Integration liefert die Datei selbst aus (statischer Pfad + `add_extra_js_url` bzw. Lovelace-Ressource). Kein npm, kein Lit-Import von unpkg; HA-eigene Elemente (`ha-card`, `ha-icon` …) dürfen verwendet werden, aber die Karte muss ohne sie lesbar bleiben.
- Modernes JS, das die HA-Frontend-Browser können (ES2020+), in einer IIFE mit `"use strict"`. Kein TypeScript ohne Build; stattdessen JSDoc-Typen an Datenstrukturen.
- Bezeichner und Kommentare US-Englisch. UI-Texte in einem `STRINGS`-Objekt (`en` + `de`), Sprache aus `hass.locale.language`, Fallback `en`. Keine Texte im Markup hart codieren.
- Kopfkommentar der Datei dokumentiert die Schnittstelle: Websocket-Commands mit Parametern und Rückgabeformen. Bei Änderungen am Backend (`websocket_api`) beide Seiten gemeinsam ändern.
- `CARD_VERSION` bei jeder Änderung erhöhen (Cache-Busting über `?v=` an der Ressourcen-URL).

## Lebenszyklus einer Karte

```js
class MyCard extends HTMLElement {
  setConfig(config) { /* validate, throw Error with a clear message, copy */ }
  set hass(hass) { /* store, decide cheaply whether a render is needed */ }
  getCardSize() { return 4; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }
  static getStubConfig() { return {}; }
  connectedCallback() { /* add document/window listeners */ }
  disconnectedCallback() { /* remove exactly those listeners, clear timers */ }
}
if (!customElements.get(CARD_TYPE)) customElements.define(CARD_TYPE, MyCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: CARD_TYPE, name: "…", description: "…" });
```

- **`set hass` wird sehr oft aufgerufen** (jede Zustandsänderung im ganzen System). Dort nichts Teures: kein Rendern bei jedem Aufruf, kein Websocket-Call. Nur rendern, wenn sich etwas für die Karte Relevantes geändert hat (eigene Entitäten, Sprache, Admin-Status), Rendern über `requestAnimationFrame`/Debounce bündeln.
- `setConfig` validiert streng und wirft verständliche Fehler (HA zeigt sie in der Karte an); Config nie mutieren, sondern kopieren.
- Alles, was in `connectedCallback` angemeldet wird (Listener, Intervalle, Subscriptions via `hass.connection.subscribeMessage`), wird in `disconnectedCallback` wieder abgemeldet. Karten werden beim Dashboard-Wechsel oft ab- und wieder angehängt.
- Doppelte Registrierung verhindern (`customElements.get` prüfen) — die Datei kann zweimal geladen werden.

## Daten und Backend

- Daten über `hass.callWS({ type: "<domain>/<command>", ... })`, nicht über REST mit eigenem Token. Laden mit Zustand `loading`/`error`/`data`, Fehlermeldung mit „Erneut versuchen“.
- Neu laden nur bei Bedarf (Mindestabstand, `visibilitychange`), nicht in jedem `hass`-Setter.
- **Berechtigungen spiegeln, nicht ersetzen:** UI blendet Schreibaktionen für Nicht-Admins aus (`hass.user.is_admin`), aber die eigentliche Prüfung macht das Backend (`@websocket_api.require_admin`). Die Karte verlässt sich nie darauf, dass das UI etwas verhindert.
- Schreibende Aktionen: Entwurf lokal halten, „ungespeicherte Änderungen“ anzeigen, vor dem Senden validieren (gleiche Regeln wie das Backend), Bestätigung bei folgenreichen Aktionen, Button während des Sendens sperren, Ergebnis/Fehler sichtbar melden, danach Serverstand übernehmen.

## Rendern und Sicherheit

- Shadow DOM (`attachShadow({ mode: "open" })`), Styles nur darin.
- **Jeder dynamische Wert in Template-Strings läuft durch `escapeHtml`**, auch IDs in Attributen. Selektoren mit dynamischen Teilen über `CSS.escape`. Nie `innerHTML` mit ungeescapten Daten vom Gerät/Backend; Inline-Styles nur aus berechneten Zahlen/Konstanten.
- Events delegieren (ein Listener am `shadowRoot`, Aktion über `data-action`), statt nach jedem Render neu zu binden.
- Beim kompletten Neu-Rendern Fokus und Eingaben erhalten (`data-focus`-Schlüssel wiederherstellen) und nicht rendern, während der Nutzer in einem Eingabefeld ist.
- Zustand in wenigen, benannten Feldern; abgeleitete Werte berechnen statt doppelt speichern. Render-Funktionen rein (Zustand → HTML), Event-Handler ändern Zustand und rufen dann `_scheduleRender()`.

## Barrierefreiheit und Bedienung

- Echte `<button>`/`<select>`/`<input>`/`<label>` verwenden; wo ein `div` klickbar sein muss: `role="button"`, `tabindex="0"`, Enter/Leertaste behandeln.
- Icon-Buttons mit `aria-label`; Meldungen mit `role="status"` bzw. `role="alert"`.
- Touch: Ziele mindestens ca. 40 px, keine Hover-only-Funktionen. Tastatur komplett bedienbar.

## Testen

- Reine Logik (Zeitraster, Validierung, Umrechnung, Formatierung) als Funktionen ohne DOM schreiben; sie lassen sich in einer Demo oder mit `node --test` prüfen, ohne Build.
- `frontend/dev/demo.html` (Offline-Demo mit gefälschtem `hass`-Objekt und `callWS`-Stub) bei Änderungen mitpflegen und im Browser durchklicken: Laden, Fehlerfall, Nicht-Admin, Speichern, Abbrechen, Deutsch/Englisch, helles/dunkles Theme, schmale Spalte.
- Keine echten Anlagendaten in der Demo (siehe `CLAUDE.md`).

## Review-Checkliste

- [ ] Kein Build/Import, IIFE, `CARD_VERSION` erhöht
- [ ] `set hass` billig, Render gebündelt, Listener/Timer werden abgemeldet
- [ ] Alles Dynamische escaped, Backend prüft Rechte selbst
- [ ] Texte in `STRINGS` (en + de), a11y-Attribute vorhanden
- [ ] Demo aktualisiert und durchgeklickt
