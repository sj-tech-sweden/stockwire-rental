# Stockwire Design System

The design system is shared with Stagewire and HyperDeck Tools and lives in its own repository:
**[sj-tech-sweden/ui](https://github.com/sj-tech-sweden/ui)**. Colours, fonts, spacing, logos and the
Penpot files are changed there, and reach this app as the npm package `@sj-tech-sweden/ui`.

- `frontend/quasar.config.js` loads the shared CSS and the Quasar brand colours.
- `frontend/src/css/app.css` holds only the styles of this app. Use the `--ec-*` variables there, not
  colour values.
- [UI_IMPROVEMENTS.md](UI_IMPROVEMENTS.md) lists improvements for this app.
