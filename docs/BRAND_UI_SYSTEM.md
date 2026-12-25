# Brand and UI System (Quasar)

Last reviewed: 2026-12-25

## Brand direction

Observed identity cues:

- Deep dark background
- Bright cable-green accent
- Technical, clean, industrial tone
- Curved cable motif as a signature element

Colours, fonts, spacing and shared components are not listed here. They live in
[sj-tech-sweden/ui](https://github.com/sj-tech-sweden/ui), which is the only source for them. Its README has the
values and the components.

## Design principles

- Functional first: operational UI with strong readability
- Brand-led accents: green used for active state, scan success, and key CTA
- Calm surfaces: dark neutrals for dense data views
- Motion with meaning: route transitions and scan feedback only

## Current UI baseline (already delivered)

- Expanded i18n coverage in key inventory and settings workflows.
- Better parity between synced/manual rental product affordances in inventory UI.
- Baseline settings for integrations, storage, and auth-management workflows.

## Component style guidance

- Buttons: rounded-md, high-contrast labels, strong hover/focus ring
- Cards: elevated dark surfaces with subtle border and green active rail
- Tables: zebra with compact density option and cards on mobile phones using q-table grid
- Scanner panels: extra-large input targets, persistent camera trigger, haptic-compatible feedback states

## Remaining UI priorities

- Light mode hardening and contrast verification across all pages.
- Mobile-first overflow and table/card adaptation completion.
- Defect and zone workflow UX consistency with inventory patterns.

## Theming modes

- dark (default)
- light
- auto (prefers-color-scheme)

## Accessibility baseline

- Minimum contrast 4.5:1 for body text
- keyboard-first nav for all admin workflows
- focus-visible styling mandatory
- reduced-motion variant for animations

## Design system artifacts

The design tokens, logos, Penpot files and contrast check live in the shared repository
[sj-tech-sweden/ui](https://github.com/sj-tech-sweden/ui), which Stagewire and HyperDeck Tools use too.
This app gets them from the npm package `@sj-tech-sweden/ui`. See `design/README.md`.

## Related docs

- `docs/ROADMAP_FROM_ISSUES.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/STORAGE_FILES_GUIDE.md`
