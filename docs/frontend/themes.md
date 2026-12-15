# Light and dark theme

The admin and report modules have a light and a dark theme. By default they follow the
operating system's setting (`prefers-color-scheme`). The "Tema" button in the menu cycles
between "Automatisk" (follow the system), "Lys" (light) and "Mørk" (dark). The choice is stored
in the browser (`localStorage`, key `osds-theme`), not on the server, so it applies per browser.

## How it works

- `static/js/theme.js` is loaded in `<head>` before `master.css`, so a page is drawn in the
  right theme from the start. It sets `data-theme="light"` or `data-theme="dark"` on `<html>`
  when the user has chosen one, and removes it for "Automatisk".
- `scss/_vars.scss` defines every colour as a CSS variable for the light theme in `:root`. The
  `dark-theme` mixin overrides them, and is applied for `:root[data-theme="dark"]` and, under
  `@media (prefers-color-scheme: dark)`, for `:root:not([data-theme="light"])`.
- If JavaScript or storage is unavailable, the page follows the system setting.

## Rules for new styles

Never write a fixed colour in a component; use a variable, so that both themes work:

| Use | Variable |
|---|---|
| Page background | `--color-body-bg` |
| Cards, tables, form fields, menus | `--color-widget-bg` |
| Text | `--color-text-main`, `--color-text-secondary`, `--color-text-faint`, `--color-text-disabled` |
| Text or icons on a coloured (primary) background | `--color-text-white` |
| Greys (borders, stripes, hover) | `--color-neutral-50` … `--color-neutral-700` |
| A shade of the text colour, e.g. shadows or dividers | `rgba(var(--rgb-ink), 0.1)` |
| A shade of the surface colour | `rgba(var(--rgb-paper), 0.8)` |
| An accent colour used as text, icon or border on a surface | the `-fg` variant, e.g. `--color-primary-fg` |
| An accent colour used as a background | the base variable, e.g. `--color-primary` |

The `-fg` variants are the same as the base colour in the light theme, and lighter in the dark
theme, so that accent text stays readable (WCAG AA, at least 4.5:1) on a dark surface. When you
add a colour, add it to both the `:root` block and the `dark-theme` mixin, and check the
contrast in both themes.

Outer box shadows and the modal backdrop stay black in both themes.

## Known limitations

- Chart.js charts on the statistics pages use colours set in JavaScript and don't follow the
  theme yet.
- Images with fixed colours (for example SVG files used as CSS backgrounds) don't follow the
  theme; draw shapes with CSS or inline SVG with `fill: currentColor` instead.
