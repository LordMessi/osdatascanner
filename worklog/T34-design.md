# T34 – Themes for admin and report (design proposal, 2026-12-10)

User decisions: each **organisation** picks the admin theme and the report theme separately
(no user override); the new theme may change **look and layout** of the same pages; Claude
proposes, the user approves before building.

Mockup canvas: https://claude.ai/artifact/KEnBdhT29ANdt5cKNeitMm (three screens in the
proposed theme "Klar": admin scanner-job list, admin scanner form, report results).

## UX review of the current screens (demo, 1440×900)

Admin:
1. Content sits in a narrow column; on a wide screen a third of the window is empty.
2. Text is small (labels ~12 px, help text ~11 px); low contrast for grey help text.
3. Scanner jobs: 15 scanner-type tabs over two rows; to see all jobs you visit each tab.
4. Organisation list: the table scrolls sideways even at 1440 px, and the actions are 5–6
   unlabelled icon buttons, partly cut off.
5. Long forms (scanner job): one column of cards, the save button only at the very bottom,
   no overview of the sections, required fields marked with a bare "*".
6. Menu: one flat list mixing daily work, setup, Django admin and the theme switch.
7. Many pages have an empty `<title>` ("| OSdatascanner"): bad for tabs, history and screen
   readers. **Bug in both themes – fix separately.**
8. Rules page needs a "Filtrér" click after choosing organisation/category.

Report:
1. Matches are hidden until a row is expanded, so a user can't see what was found without
   clicking; the match table header wraps ("Anonymiseret matc / h").
2. Rows don't say which rule matched or when; source is only an icon.
3. Only ~3 results above the fold; 10 per page, no page-size choice.
4. Filters are separate dropdowns each with its own "Ryd"; no search.
5. Navigation differs from the admin module (top bar vs side menu). In "Klar" the report
   module gets the same left menu as admin (user's choice, 2026-12-10).

Upstream bug found on the way: `makefake` imports `engine2.model.sbsys`, which no longer
exists, so the report dev-data command crashes.

## Proposed theme "Klar"

- Same brand colour (#21759c family) and Inter font; 15 px base text, 13–14 px secondary;
  light borders instead of heavy shadows; 8–12 px corners; colours via the existing CSS
  variables so dark mode keeps working.
- Admin: grouped side menu (Scanning / Organisation / Kontrol), theme and user in a slim top
  bar with breadcrumbs; content up to 1280 px wide.
- Lists: one list per object with search and filters (scanner type as a filter, not tabs),
  status as a readable badge, one main action per row plus a labelled "Flere ▾" menu.
- Forms: section index beside the form, sections numbered, advanced options folded, Save and
  Cancel in a bar that stays at the bottom of the window.
- Report: same left menu, top bar and logo as admin (groups Resultater / Overblik /
  Hjælp; links the user may not see, such as DPO-overblik, are hidden as today).
- Report results: each result shows rule badges, source, scanner job, date and the first match in
  context; "Håndtér ▾" as the main action and a link to open the item; summary figures at the
  top; search, sorting and page size.

## How it would be built

- Shared model: `Organization.admin_theme`, `Organization.report_theme` (choices
  `classic`, `klar`; default `classic`), synced to the report module, audited, set on the
  organisation's settings page.
- Admin users: the theme of their organisation (same resolution as the language, T20); an
  admin with several organisations gets Classic unless they all chose the same.
- Pages: `data-ui-theme` on `<html>`; a theme stylesheet `scss/themes/_klar.scss` scoped under
  it; layout differences through template blocks/includes chosen by theme for the base
  layout, navigation, list toolbars, tables and form footer – page templates stay shared, so
  features and fixes land in both themes.
- Classic stays exactly as today. Every new text in all 10 languages (T33).
- Order: base layout + navigation → lists → forms → report results → remaining pages.
