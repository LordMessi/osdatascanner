# T27 — Official GDPR texts per country (first pass)

Date: 2026-12-10. GDPR downloaded in all 24 languages: `legal/SOURCES.md` (URL, size,
SHA-256, licence per file).

## EUR-Lex (verified)

- The GDPR, Regulation (EU) 2016/679, OJ L 119, 4.5.2016, pp. 1–88:
  https://eur-lex.europa.eu/eli/reg/2016/679/oj
- Official text in all 24 EU languages as HTML and PDF. URL pattern (replace `DA` with the
  language code):
  - PDF: `https://eur-lex.europa.eu/legal-content/DA/TXT/PDF/?uri=CELEX:32016R0679`
  - HTML: `https://eur-lex.europa.eu/legal-content/DA/TXT/HTML/?uri=CELEX:32016R0679`
  - Metadata (XML notice): the page's "Download notice" link.
- Consolidated version: 04/05/2016 (`CELEX:02016R0679-20160504`), i.e. the corrigenda.
- **EUR-Lex does not hold the national laws.** A regulation applies directly, so there is no
  transposition; the member states' supplementary laws (like the Danish Data Protection Act)
  are published in each country's own legal gazette, not on EUR-Lex. No "national
  transposition" section was found for the act.
- **Licence:** reuse allowed for commercial and non-commercial purposes (Commission Decision
  2011/833/EU); editorial content and consolidated texts are CC BY 4.0 — "acknowledge the
  source" and indicate changes. Metadata is CC0. Source: EUR-Lex legal notice,
  https://eur-lex.europa.eu/content/legal-notice/legal-notice.html

## Denmark

- The Danish Data Protection Act (databeskyttelsesloven), lov nr. 502 af 23. maj 2018:
  https://www.retsinformation.dk/eli/lta/2018/502
- Not yet verified: the page is rendered by JavaScript and could not be read by the fetch
  tool. Still to check in a browser: current consolidated version (lovbekendtgørelse), download
  formats (PDF/XML), and retsinformation.dk's reuse terms.

## What matters for rules

The GDPR itself defines the special categories (art. 9) and criminal data (art. 10). What
differs per country is in the national laws: national ID numbers (Denmark: CPR, databeskyttel-
sesloven § 11), age of consent for children's data (art. 8, 13–16 by country), and extra
categories. Rules for another country need its ID number format and these national
provisions, more than the GDPR text.

## Next

- Done: the GDPR was downloaded in 24 languages and checked; the user decided the PDFs aren't
  needed. The repository has `docs/legal-sources.md` instead: where to get any language, licence,
  SHA-256 of each official PDF. No legal texts are committed.
- For each country, find the national supplementary law in its official gazette and record
  the same. This is a research task of its own (27 countries plus EEA).
- Confirm where the files should live: in the repository (licence must allow redistribution —
  EUR-Lex does, national gazettes vary) or only in the worklog.
