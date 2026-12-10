---
name: lovelace-card-css
description: CSS für Lovelace-Karten von HA-Custom-Integrationen (HA-Theme-Variablen, ha-card, helles/dunkles Theme, Shadow-DOM-Styles, Layout in Sections/Masonry, Responsivität, Kontrast, Fokus). Verwenden beim Gestalten oder Ändern der Styles einer Karte unter custom_components/*/frontend/.
---

# CSS für Lovelace-Karten

Eine Karte soll aussehen, als gehöre sie zu Home Assistant — **nicht** eigenständig „designt“. Sie übernimmt das Theme des Nutzers. Vorbild: `STYLES` in `bosch-schedule-card.js`. Verhalten/JS: Skill `lovelace-card-js`.

## Theme-Variablen statt Farben

- Farben, Radien, Schatten ausschließlich über HA-Variablen, jeweils mit Fallback:
  - Fläche: `var(--ha-card-background, var(--card-background-color, #fff))`
  - Text: `--primary-text-color`, `--secondary-text-color`, `--disabled-text-color`
  - Akzent: `--primary-color`, Text darauf `--text-primary-color`
  - Linien: `--divider-color`; Flächen zweiter Ebene: `--secondary-background-color`
  - Status: `--error-color`, `--warning-color`, `--success-color`, `--info-color`
  - Karte: `--ha-card-border-radius`, `--ha-card-border-width`, `--ha-card-border-color`, `--ha-card-box-shadow`
- Keine festen Hex-Farben außer als Fallback. Für Datenfarben (z. B. Temperaturskala) eine kleine, benannte Skala als Konstanten definieren und **in hellem und dunklem Theme** auf Lesbarkeit prüfen; Text auf farbigen Flächen mit ausreichendem Kontrast (WCAG AA, 4,5:1 für normalen Text).
- Halbtransparente Fallbacks (`rgba(127,127,127,0.12)`) funktionieren in beiden Themes; reines Weiß/Schwarz nicht.
- Schrift: `font: inherit`, keine eigenen Fonts, Größen relativ (`em`/`rem`). Zahlen in Tabellen/Zeitachsen mit `font-variant-numeric: tabular-nums`.

## Struktur im Shadow DOM

- Alle Styles in einem `<style>` im Shadow Root; `:host { display: block; }`. Keine globalen Selektoren, kein `!important`.
- Äußerer Rahmen ist `<ha-card>` (bzw. ein Container, der dessen Variablen nutzt) — nicht Hintergrund/Schatten doppelt setzen.
- Klassen nach Bedeutung benennen (`.day-row`, `.bar-msg.error`), nicht nach Aussehen (`.red-box`). Zustände als Modifier (`.selected`, `.invalid`, `.today`) bzw. Attribute (`[disabled]`, `[aria-pressed="true"]`).
- Abstände über wenige Werte (z. B. 4/8/12/16 px) konsistent; bei mehr als drei Wiederholungen als Custom Property am `:host` definieren (`--bsc-gap: 8px`), Präfix der Karte gegen Kollisionen.

## Layout und Responsivität

- Karte muss in **Sections-Dashboard** (Grid, `getGridOptions`) und **Masonry** funktionieren, von schmaler Spalte (~300 px) bis voller Breite. Flexbox/Grid mit `flex-wrap`/`minmax()`, keine festen Breiten in px für Container.
- Statt Media Queries auf das Fenster lieber Container Queries (`container-type: inline-size` am Kartencontainer, `@container (max-width: 400px)`), denn die Kartenbreite ist unabhängig von der Fensterbreite.
- Lange Namen: `overflow-wrap: anywhere` bzw. `text-overflow: ellipsis` mit `title`; nie horizontales Scrollen der ganzen Karte.
- Sticky-Elemente (z. B. Speichern-Leiste) nur innerhalb der Karte und mit Kartenhintergrund.

## Interaktion und Barrierefreiheit

- Sichtbarer Fokus für alles Bedienbare: `:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }` — `outline: none` nur mit gleichwertigem Ersatz.
- Touch-Ziele ≥ 40 px Höhe/Breite; Hover nur als Zusatz, nie als einzige Information.
- `@media (prefers-reduced-motion: reduce)` respektieren; Animationen kurz und funktional (Zustandswechsel), nicht dekorativ.
- Zustände nicht nur über Farbe kodieren (zusätzlich Symbol, Text, Rahmen).
- Disabled-Zustände deutlich (`opacity` + `cursor: not-allowed`) und auch für Screenreader (`disabled`-Attribut, nicht nur Klasse).

## Prüfen

- In `frontend/dev/demo.html` bzw. im echten Dashboard ansehen: helles **und** dunkles Theme, schmale und breite Spalte, Deutsch (längere Texte), Fehler-/Leerzustand, Tastaturbedienung.
- Bei UI-Reviews zusätzlich den Skill `web-design-guidelines` heranziehen (falls verfügbar).

## Review-Checkliste

- [ ] Nur HA-Variablen mit Fallback, kein festes Weiß/Schwarz
- [ ] Hell/dunkel und schmal/breit geprüft, Kontrast ausreichend
- [ ] Fokus sichtbar, Touch-Ziele groß genug, Zustände nicht nur farbig
- [ ] Keine globalen Styles, kein `!important`, Custom Properties mit Präfix
