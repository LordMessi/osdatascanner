# T31 — Rules for other countries: what to detect, and the law behind it

**Purpose (user, 2026-12-10):** this research is for building **rules that find GDPR data in
mails, documents etc.** for countries other than Denmark. What matters is what a rule can
detect, so each country needs the same building blocks as the Danish rules in
`engine2/rules/`:

| Danish rule today | Building block needed per country |
|---|---|
| `CPRRule` (format, mod-11, probability, context words "cpr") | National ID number: format, date encoding, check digit, words that appear next to it, published test numbers |
| `OrderedWordlistRule` with `da_…_laegehaandbog_stikord` | Health and other sensitive words in the language, from a source we may reuse |
| `NameRule` with Statistics Denmark name lists | First names and surnames with an open licence |
| `AddressRule` with the Danish address register | National address register with an open licence |
| `PassportRule` (MRZ) | Nothing country-specific (MRZ is international) |
| `DanishLicensePlateRule` | Licence plate format (lower priority) |

The law references below only back up *why* something is personal or sensitive data; the age
of consent is kept for completeness but doesn't affect detection.

## Verified so far: national ID numbers (from the issuing authority, 2026-12-10)

| Country | Identifier | Format | Date / century | Check | Test numbers | Watch out |
|---|---|---|---|---|---|---|
| Sweden | Personnummer | `YYMMDD-NNNC`, 10 digits; `+` instead of `-` from the year the person turns 100 | YYMMDD; century not encoded | Skatteverket only says "calculated by machine" from the birth date and individual number. **Luhn (mod 10) over the 9 first digits, confirmed empirically:** all 44,622 of Skatteverket's official test personnummer (open data, updated 8 Dec 2026) pass it | **Official test numbers:** ~44,600 testpersonnummer (born 1890–2027) and ~2,000 testsamordningsnummer, **CC0**, from Skatteverket's developer portal (EntryScape rowstore, JSON/CSV/Excel). Blocked so never issued to real people. No common pattern (most have individual number 23x or 98x), so a rule can't recognise them by shape | The date may be a nearby day when a day's numbers run out (like CPR); 2nd-last digit odd = man |
| Sweden | Samordningsnummer | As personnummer | Day + 60 | As personnummer | — | — |
| Norway | Fødselsnummer | 11 digits | DDMMYY (sometimes the date the number was given instead); century from the individual number (folkeregisterforskriften § 2-2-1): 500–749 = 1854–1899, 000–499 = 1900–1999, 900–999 = 1940–1999, 500–999 = 2000–2039 | Two check digits (Skatteetaten, "Nytt fødselsnummer fra 2032", API documentation): r1 = (d1·3 + d2·7 + m1·6 + m2·1 + å1·8 + å2·9 + i1·4 + i2·5 + i3·2) mod 11; **today** k1 = 11 − r1; **numbers issued from 1 Jan 2032** k1 ∈ {11, 12, 13, 14} − r1 (minus 11 again if above 10); k1 = 10 is never issued. k2 = 11 − ((d1·5 + d2·4 + m1·3 + m2·2 + å1·7 + å2·6 + i1·5 + i2·4 + i3·3 + k1·2) mod 11), never 10. (11 counts as 0.) Their three examples check out | Synthetic test numbers: month + 80 (Skatteetaten's published validator) | From 2032 numbers are gender-neutral and the individual number no longer gives the century: a rule must accept both checks and not read sex or century from new numbers. 9th digit odd = man only for older numbers |
| Norway | D-nummer | 11 digits | First digit + 4 (i.e. day + 40) | As fødselsnummer | — | Becomes "inactive" after 5 years but stays valid |
| Finland | Henkilötunnus | `DDMMYY` + century sign + `NNN` + check character | Sign: `+` 1800s; `-` `Y` `X` `W` `V` `U` 1900s; `A`–`F` 2000s (new signs from 1 Jan 2023) | 9 digits (date + individual number) mod 31 → `0123456789ABCDEFHJKLMNPRSTUVWXY` (no G I O Q Z); the sign is not in the check | Illustrations only (`131052-308T`). **No public DVV test file:** test codes use individual numbers 900–999 (format-valid, never issued); DVV hands out test data on request (testaus@dvv.fi, DVV birth-API test guide, 14 Feb 2024). `010181-900C` (Kanta) and `020594X903P` (Suomi.fi test users) both pass mod 31 | Individual numbers 002–899; odd = man; more signs may come |
| Iceland | Kennitala | `DDMMYY-NNCD`, 10 digits | DDMMYY; last digit 9 = 1900s, 0 = 2000s (8 also used, meaning not stated) | Mod 11, weights 3 2 7 6 5 4 3 2 on digits 1–8 | Six synthetic numbers that fail the check, published 18 Feb 2026 for testing | **From 14 Dec 2026 new numbers are issued without a valid check digit** — a rule must not require it |
| Germany | Steuer-ID | 11 digits, the 11th a check digit (StIdV § 1); no leading 0 except **test** IdNr | Contains no information about the person (BZSt) | **Confirmed from ELSTER** ("Prüfung der Steuer- und Steueridentifikationsnummer", Bayerisches Landesamt für Steuern, Stand 16 Nov 2026, §2.2 p. 6–8, download.elster.de): ISO 7064 MOD 11,10 as C code — p = 10; for each of digits 1–10: s = (d + p) mod 10, s = 10 if 0; p = 2s mod 11; check = 11 − p, 10 → 0. **Plus:** in digits 1–10 exactly one digit occurs twice or three times; a digit occurring three times may never be in three directly adjacent positions. No numbers with leading 1, 2, 3 before 2014. All six examples in its table 2-1 pass (checked 2026-12-10). BZSt's ZfA schema (`[0-9]{11}`) and the OECD TIN sheet don't give the check | ELSTER's table 2-1 lists `02476291358` as a TestID (leading 0 = test number; ERiC has an API for test IdNr) and five illustrative IDs from ITZBund's concept that "may never be used" for transmissions | Not a general national ID; matches many 11-digit numbers, so needs context words. Use is limited to tax procedures (OECD TIN sheet, AO § 139b) |
| Netherlands | BSN | 9 digits (8 allowed; add a leading zero for the check) | None — the number contains no information about the person (RvIG) | "Elfproef": 9·s0 + 8·s1 + 7·s2 + 6·s3 + 5·s4 + 4·s5 + 3·s6 + 2·s7 − 1·s8 divisible by 11 (Logisch Ontwerp BSN 2025.Q4, p. 29–30) | **Official test set:** RvIG "Testset persoonslijsten proefomgeving BRP-V" (`20261101_Testset_persoonslijsten_proefomgeving_BRPV.ods`, 1.29 MB, dated 1 Nov 2026, rvig.nl/testsetpersoonslijstenproefomgevingBRPV); rvig.nl content is **CC0** unless marked otherwise. **Verified 2026-12-10** (downloaded with the user's OK): sheet `inhoud_PL` has 1,031 test BSNs (1,025 distinct; 1,012 start `9999`, 13 start `0000`, others `9001`/`01xx`); 1,027 pass the elfproef. 4 fail: `999999245` is marked in the file itself "BSN voldoet niet aan 11-proef" (deliberate negative test); `999992306`, `999995657`, `999991866` are not marked — treat as faults in the set. Good negatives/positives for rule tests | Identical to the old sofinummer; may only be used where a law allows it (UAVG art. 46) |
| Poland | PESEL | `RRMMDDPPPPK`, 11 digits | Month + 80 (1800s), +0 (1900s), +20 (2000s), +40 (2100s), +60 (2200s) | Weights 1-3-7-9-1-3-7-9-1-3 on the first 10 digits, keep last digit of the sum, K = (10 − that) mod 10 (gov.pl, "Czym jest numer PESEL", updated 18.03.2026); checked against its example 02070803628 | Example only | 10th digit even = woman, odd = man |
| Czechia | Rodné číslo | `YYMMDD/NNNN`, 10 digits; 9 digits with 3-digit ending for people born before 1 Jan 1954 | Month + 50 for women; when a day's numbers run out, + 20 (men) / + 70 (women) | Whole 10-digit number divisible by 11; 9-digit numbers have no check (zákon 133/2000 Sb. § 13, current version from 1.1.2025) | None | Slovak numbers issued before 1993 count as Czech too |
| Slovakia | Rodné číslo | As Czechia: 9 digits before 1954, 10 digits from 1954 | Month + 50 for women (no + 20/+ 70 rule in the Slovak law) | Whole 10-digit number divisible by 11 (zákon 301/1995 Z. z. § 2, version from 15.07.2024) | None | — |
| Estonia | Isikukood | `GYYMMDDSSSC`, 11 digits (Estonian Tax and Customs Board's OECD TIN sheet) | G = sex and century: 1–2 1800s, 3–4 1900s, 5–6 2000s; odd = man | Formed per standard **EVS 585**, which is sold, not published; since 2 Dec 2025 the law only *presumes* a code follows EVS 585. The Estonian TIN sheet only says "C a checksum". (Lithuania's official sheet publishes the same two-stage mod-11 check, see Lithuania; secondary sources say Estonia uses it too — not confirmed for Estonia) | None | Like Iceland, don't require the check digit |
| France | NIR | 13 characters `SAAMMLLLLLNNN` + 2-digit key (15 with key) | S = 1 or 2; month 01–12, or 20, 30–42, 50–99 (unknown or special months); place of birth 5 characters (department 01–99, 2A or 2B + commune; 99 + country for foreign-born); order number 001–999 (DSN cahier technique 2026.1, net-entreprises.fr). **ANS Référentiel INS v2.1 §3.1.2 (Feb/Jun 2024, esante.gouv.fr):** form set by décret n° 82-103 of 22 Jan 1982; the 5 place characters are "in some cases" not a geographic code (to avoid collisions with people born 100 years earlier, or rank > 999) | **Key = 97 − (13-digit number mod 97)**, confirmed on INSEE's own example (Courrier des statistiques N8, 29 Nov 2022, encadré 1: `1 21 12 77 131 232 - 50`; 1211277131232 mod 97 = 47, 97 − 47 = 50). INSEE and ANS state only "a 2-digit control key", not the formula; the decree is on Légifrance (bot check). **Corsica 2A→19, 2B→18 before the mod: secondary sources only** | INSEE example above; no published test set found | Provisional numbers and the NIA (numéro d'immatriculation d'attente, given by CNAV until a NIR is attributed) exist; whether a NIA carries a valid key was not found. Key is 01–97. INSEE: sex digit is changed on change of legal sex; people born in Algeria before 1962 may switch to old Algerian department codes; the year has 2 digits, so 100-year collisions happen |
| Italy | Codice fiscale (persone fisiche) | 16 characters: 3 letters surname, 3 letters first name, 2 digits year, 1 letter month (A B C D E H L M P R S T = Jan–Dec), 2 digits day (+ 40 for women), 4 characters birthplace (1 letter + 3 digits: Italian comune or foreign state code), 1 check letter (**DM 23 dicembre 1976 artt. 2–7**, text published in Gazzetta Ufficiale, read 2026-12-10 on gazzettaufficiale.it as annex to the act 098A2638, GU 1 Apr 1998) | Year has 2 digits, century not encoded; day 41–71 = woman | **Art. 7:** each of the first 15 characters is converted by position — **even positions (2nd, 4th, …, 14th):** A/0 = 0, B/1 = 1 … J/9 = 9, K = 10 … Z = 25; **odd positions (1st, 3rd, …, 15th):** A/0 = 1, B/1 = 0, C/2 = 5, D/3 = 7, E/4 = 9, F/5 = 13, G/6 = 15, H/7 = 17, I/8 = 19, J/9 = 21, K = 2, L = 4, M = 18, N = 20, O = 11, P = 3, Q = 6, R = 8, S = 12, T = 14, U = 16, V = 10, W = 22, X = 25, Y = 24, Z = 23; sum mod 26 → A (0) … Z (25). Implemented and gives `U` for the common example `RSSMRA80A01H501` | None found from the Agenzia | **Omocodia (art. 6):** when two people share the first 15 characters, digits in the 7 numeric positions (7, 8, 10, 11, 13, 14, 15) are replaced from the right by letters 0=L 1=M 2=N 3=P 4=Q 5=R 6=S 7=T 8=U 9=V — a rule must accept letters there. **Provisional codes (art. 10)** for persons are 11 digits like entities. Valid code may have wrong personal data (art. 10) |
| Italy | Codice fiscale (entities, provisional for persons) | 11 digits: 7-digit serial, 3-digit province/office code, check digit (DM 1976 artt. 8–10) | — | **Art. 9 (Luhn):** sum of the 5 odd-position digits + each even-position digit doubled (two-digit results reduced by adding digits); check = (10 − units digit of the total), units digit of that. Implemented; gives 1 for the Agenzia delle Entrate's own code 06363391001 | — | Same 11-digit form as the partita IVA; context words needed |
| Luxembourg | Numéro d'identification (matricule) | 13 digits | Birth date first (loi du 19 juin 2013 relative à l'identification des personnes physiques, art. 1(2), legilux: "date of birth, a unique sequential range per date of birth and two control numbers") — usually `YYYYMMDD` + 3-digit sequence (the YYYYMMDD order is from the OECD sheet's layout and secondary sources) | **12th digit = Luhn over the first 11 digits; 13th digit = Verhoeff over the first 11 digits** — Administration des contributions directes, OECD TIN sheet for Luxembourg (PDF created 10 Aug 2021). The law and legilux don't give the algorithm; no règlement grand-ducal with it was found | None | Found on the social security card, not on ID documents (OECD sheet). Wrong or incomplete numbers are replaced; adoption gives a new number (art. 1(3)–(4)) |
| Romania | CNP | 13 digits `SAALLZZJJNNNC` | **Official (ANAF, OECD/EU TIN sheet, PDF of 27 Feb 2025):** S = 1/2 men/women born 1900–1999, 3/4 1800–1899, 5/6 2000–2099, 7/8 foreign residents; then YYMMDD; county code JJ only 01–47, 51, 52, 70 or 80–83; last 4 digits "a unique assigned number" | **Check digit not given by any official source read.** Secondary only: weights 2 7 9 1 4 6 3 5 8 2 7 9 on digits 1–12, sum mod 11, 10 → 1. The ANAF sheet's own sample `1010100012345` does **not** pass that check (gives 7), so it is a placeholder, not a test number. The defining act (HG 1375/2006 norms, possibly replaced by HG 295/2021) is only on legislatie.just.ro, which dropped every connection (browser and fetch, 2026-12-10) | None | Secondary sources also mention S = 9 for foreigners; the ANAF sheet lists only 1–8. ANAF issues a separate 13-digit NIF for non-residents starting with 9 |
| Spain | DNI / NIF; NIE | DNI: 8 digits + letter; NIE: X, Y or Z + 7 digits + letter (Ministerio del Interior); the tax agency's OECD sheet adds K, L, M + 7 digits + letter for special NIFs of natural persons | No date | **Number mod 23 → `TRWAGMYFPDXBNJZSQVHLCKE`** (remainder 0 = T … 22 = E); for NIE replace X→0, Y→1, Z→2 first. Example 12345678 → Z (interior.gob.es, "Cálculo del dígito de control del NIF/NIE", read 2026-12-10; legal basis RD 255/2025 art. 12) | Ministry example only | Letter check is strict; 8-digit numbers + letter are common in Spanish text, so context words help (DNI, NIF, NIE) |
| Lithuania | Asmens kodas | 11 digits `GYYMMDDNNNC` | G = 1–6 (sex and century, as Estonia) | **Two-stage mod 11 (official, Lithuanian tax authority, OECD TIN sheet):** weights 1 2 3 4 5 6 7 8 9 1 on digits 1–10, sum mod 11; if 10, weights 3 4 5 6 7 8 9 1 2 3, sum mod 11, and if 10 again the check is 0. Both of its samples (`33309240064`, `10101010005`) pass (checked 2026-12-10) | Samples only | — |
| Latvia | Personas kods | 11 digits, may be written `XXXXXX-XXXXX` | **Old (until 30 Jun 2017):** DDMMYY + 7th digit century (0 = 1800s, 1 = 1900s, 2 = 2000s) + 4 digits; **new (from 1 Jul 2017):** starts with 3, 2nd digit 2–9, rest random, no date. People with old codes may switch once (Latvian State Revenue Service, OECD TIN sheet) | Not stated for either form; **new codes have no published check** | None | New codes carry no date or sex; a rule must accept `3[2-9]` + 9 random digits, i.e. needs context words |
| Croatia | OIB | 11 digits, 10 random + check | No date | ISO 7064 MOD 11,10 (Croatian tax administration, OECD TIN sheet) — the same algorithm as the German IdNr check above | None | Used for persons and companies alike |
| Hungary | Adóazonosító jel (tax ID); TAJ szám; személyi azonosító (old personal number) | **Tax ID:** 10 digits, digit 1 always 8. **TAJ:** 9 digits, digits 1–8 a running serial (no information), digit 9 check ("CDV"). **Személyi azonosító:** 11 digits; digit 1 = sex + century (+ citizenship before 1997): born before 1997: 1/2 Hungarian man/woman born after 1 Jan 1900, 3/4 before; 5–8 the same for non-Hungarians; born after 1996: 1/2 man/woman 1997–1999, 3/4 man/woman from 2000; digits 2–7 YYMMDD, 8–10 birth serial | Tax ID: digits 2–6 = days from 1 Jan 1867 to the birth date; 7–9 random. TAJ: none. Personal number: YYMMDD + century from digit 1 | **Official, Act XX of 1996, annexes 1–3** (njt.jog.gov.hu, version in force from 1 Oct 2026, read 2026-12-15 in the in-app browser). Tax ID: digits 1–9 × weights 1…9, sum mod 11 = digit 10; serials giving remainder 10 are not issued. TAJ: digits 1–8, odd positions × 3, even × 7, sum mod 10 = digit 9. Personal number born before 1997: digits 1–10 × weights 1…10, sum mod 11 = digit 11; born after 1996: weights **reversed** (digit 10 × 1, digit 9 × 2 … digit 1 × 10), mod 11; remainder 10 never issued | None | The old personal number is restricted by law and should be rare in new documents, but appears in old files — a rule must try both weightings. TAJ carries no date, so false positives on any 9-digit number with a valid mod-10 check: needs context words |
| Portugal | NIF | 9 digits: 8 sequential + 1 check digit; individuals start 1–4, `45` = non-resident individuals taxed only at source (**official: DL 14/2013 art. 4**, diariodarepublica.pt, read 2026-12-15); AT started the `3` range for individuals in mid-2019 (Portal das Finanças note, 8 Apr 2019); 5–9 entities (OECD TIN sheet) | No date | Neither the decree nor AT publishes the algorithm — **secondary only:** weights 9…2 on digits 1–8, mod 11, check = 11 − r, 10/11 → 0 | None | Old rules that accept only 1/2 as first digit miss NIFs from 2019 on |
| Slovenia | EMŠO; davčna številka | **EMŠO:** 13 digits DDMMYYYRRZZZK: DD, MM, 3-digit year, RR register (50 = Slovenia; when serials for a date run out the next free register is used, 2024 amendment), ZZZ 000–499 men / 500–999 women, K check. **Tax number:** 8 digits, first not 0, 7 random + check (OECD TIN sheet) | EMŠO: 3-digit year (century implicit) | **EMŠO official:** Uredba o načinu določanja osebne identifikacijske številke, Uradni list RS 8/99 and 43/24, art. 4 (pisrs.si URED342, unofficial consolidated text NPB 1, read 2026-12-15): weights 7 6 5 4 3 2 7 6 5 4 3 2, sum mod 11, check = 11 − r, r = 0 → 0; r = 1 never issued (serial skipped). Example `0101006500006` (Slovenian Wikipedia, secondary) passes. Tax number: "module 11", weights not published (secondary only) | None | Register codes other than 50 come from other former-Yugoslav republics' JMBG, which uses the same layout and check — one rule can cover them |
| Belgium | Rijksregisternummer / numéro d'identification (Registre national) | 11 digits YYMMDD + NNN + CC; NNN odd = man (001–997), even = woman (002–998) | YYMMDD; century only through the check digits | **Official, IBZ instruction TI 000** (Registre national, version 15 May 2016, read 2026-12-15 via pdftotext): CC = 97 − (9-digit number mod 97); for people born from 1 Jan 2000 a `2` is put in front before the division (10-digit number). Incomplete dates: month and/or day `00` (example `40 00 00 955-81`); when serials run out day 01, 02 … is used; unknown date → fictitious 01 00 1900 / 01 00 2000. Examples `42.01.22.051-81` and `40 00 01 001-33` pass; **`40 00 00 955-81` does not** (gives 79) — a typo in the instruction | The three IBZ examples | Bis numbers (month + 20 / + 40, KSZ/BCSS) are not in TI 000 — **secondary only**. A rule must try both the 9- and the 2-prefixed 10-digit check and allow month/day 00 |
| Bulgaria | ЕГН (единен граждански номер) | 10 digits: YYMMDD, 3-digit serial (000–999), check | Month + 20 for people born up to 31 Dec 1899, + 40 for 1 Jan 2000 – 31 Dec 2099 | **Official, Наредба № РД-02-20-9 от 21.05.2012, art. 104** (as amended to ДВ бр. 15/2025; grao.bg PDF, page 25 read on screen in the in-app browser — its text layer has no Cyrillic). Digits 1–9 × weights 2 4 8 5 10 9 7 3 6, sum mod 11 = check; remainder 0 or 10 → 0. **Digit 9 even = man, odd = woman** | None | Many secondary sources describe digit 9 as sex digit the same way; the law (ЗГР art. 11) delegates the format to this regulation |
| Germany (pension) | Versicherungsnummer der Rentenversicherung | 12 characters: 2-digit area number, DDMMYY, initial letter of the birth surname, 2-digit serial (00–49 men, 50–99 women, no sex or "divers"), check digit | DDMMYY; no century | **Official, VKVV § 2** (gesetze-im-internet.de, last amended 12 Jun 2020, read 2026-12-15): letter → 2-digit alphabet position, giving 12 digits; × factors 2 1 2 5 7 1 2 1 2 1 2 1; cross sum of each product; total mod 10 = check digit. Unproven birth dates: layout set by the social insurance bodies (§ 33a SGB I) — dates may not be real | None in the regulation | Different from the Steuer-ID; the letter in position 9 makes it easy to match with a pattern like `\d{8}[A-Z]\d{3}` |
| Greece | AMKA | 11 digits; first 6 = DDMMYY (secondary) | DDMMYY | **Secondary only:** Luhn over 11 digits. Official texts (Law 4826/2021 art. 74, KYA Φ80320/109864/14-12-2023) are on amka.gr but their PDFs have no usable text layer. **Official pitfall** (amka.gr FAQ 19): since 1 Jun 2009 a corrected birth date does not change the AMKA, so the date part can be wrong | None | ΑΦΜ (tax number): 9 digits, no structure given (OECD sheet); check algorithm secondary only |
| Austria | Sozialversicherungsnummer (VSNR) | 10 digits: 3-digit serial, check digit, DDMMYY (secondary) | DDMMYY | **Secondary only:** weights 3 7 9 (0) 5 8 4 2 1 6, mod 11, check in position 4. Not found on sozialversicherung.at or RIS; Steuernummer 9 digits `99-999/9999` (OECD sheet), no check | None | Unknown dates may use invalid months — secondary |
| Ireland | PPSN | 7 digits + 1 or 2 letters (`1234567T`, `1497955KA` — OECD TIN sheet, Irish Revenue) | No date | **Secondary only:** weights 8…2, second letter × 9 (A=1 …), mod 23 → letter (0 = W). gov.ie PPSN page gone (404) | OECD sheet examples (format only) | — |

What this means for rules:
- **Denmark already has the same problem as Iceland:** CPR numbers without a valid mod-11 check
  digit have been issued since 2007, which is why `CPRRule` uses probability and context instead
  of rejecting them. Iceland (from 14 Dec 2026) and Sweden/Norway (date may not be the real
  birth date) need the same approach: format + plausible date + context words, check digit as
  extra evidence, not a requirement.
- **Finland** is the opposite: the check character is strict and the century sign is part of
  the number, so a rule can be precise.
- **Germany and the Netherlands** have numbers without dates: plain 9- and 11-digit numbers are
  everywhere, so these rules need context words ("Steuer-ID", "IdNr", "BSN",
  "burgerservicenummer") to avoid false matches.
- **Strict checks that a rule can require** (no known numbers issued without them): Finland,
  Italy (but accept omocodia letters), Spain (DNI/NIE letter), Germany IdNr (plus the
  repeated-digit rule), Netherlands, Poland, Czechia/Slovakia 10-digit numbers, Lithuania.
  France's key is safe for real NIRs, but the 5 place characters may be non-geographic.
- **Numbers without a date or check** need context words: Latvia's new codes (from 2017),
  Croatia OIB, Portugal/Greece/Slovenia tax numbers, Germany IdNr, Netherlands BSN.
- **Luxembourg** has two independent check digits (Luhn + Verhoeff), so a random 13-digit
  number passes by chance only 1 in 100 times: a strong signal even without context.

**About the OECD TIN sheets used above:** each sheet is written and sent by the country's own
tax administration (named in the sheet) and published by the OECD
(`oecd.org/tax/automatic-exchange/crs-implementation-and-assistance/tax-identification-numbers/<Country>-TIN.pdf`)
and by the European Commission's TIN portal. They are treated here as official statements of
the tax authority, read 2026-12-10. Sheets fetched and read: AT, BE, BG, CY, DE, EE, ES, FR,
GR, HR, HU, IE, IT, LT, LU, LV, MT, PT, RO, SI. AT, BE, BG, GR and IE describe only tax numbers
(no check algorithm); MT: 7 digits + letter (M, G, A, P, L, H, B, Z) for Maltese nationals;
CY: 8 digits + check letter (algorithm not given); IE: PPSN-style 7 digits + 1–2 letters.


Date: 2026-12-10. Purpose: what rules for countries other than Denmark need from each country's
law, and where the official text is. **Status column:** *checked* = confirmed in this pass by
the official gazette or the data protection authority; *sources agree* = two or more independent
secondary sources (law firms, EU agencies) agree, official text not yet read; *to check* = from
known references only. Nothing here is legal advice; every row must be checked against the
official text before a rule relies on it.

## Verified so far: word lists and names (2026-12-10)

| What | Source | Licence (as stated by the publisher) | Usable for rules? |
|---|---|---|---|
| Swedish names | SCB: first names, given names and surnames with at least 2 bearers, 31 Dec 2022 (xlsx); tables with ≥ 10 bearers 1999–2020 | Open statistics data CC0 1.0; other material CC BY 4.0, cite "Källa: SCB" | **Yes.** SCB stopped name statistics in 2024, so the 2022 file is the last one |
| Finnish names | DVV "Väestötietojärjestelmän suomalaisten nimiaineistot" on avoindata.suomi.fi (dataset id `none`): first names (men/women, first/other given name) and surnames, xlsx, updated 4 Aug 2026; living Finnish citizens only; first names with < 5 and surnames with < 20 bearers left out | **CC BY 4.0** (dataset metadata, read in the in-app browser 2026-12-10) | **Yes**, with attribution to DVV |
| Norwegian names | SSB Statistikkbanken tables **10501** (persons by girls' and boys' first names, 2013–2025), **10467** (born, by first name, 1880–2025) and **12891** (surnames used by 200 or more persons, 2018–2025), all updated 28 Jan 2026; plus an xlsx of protected surnames 2025 | **CC BY 4.0** (ssb.no/diverse/lisens) | **Yes**, credit "Statistisk sentralbyrå". Surnames only from 200 bearers, so rarer surnames are missing |
| Polish names | Ministerstwo Cyfryzacji on dane.gov.pl, from the PESEL register: **1667** first names in PESEL, **1501** the same incl. deceased, **1681** surnames, **568** surnames incl. deceased (men/women, by voivodeship; single occurrences left out), **219** names given to children per year (2025 lists dated 20 Jan 2026; threshold 2 bearers from 2013, 5 before) — xlsx/csv, yearly | **CC0 1.0** (dataset metadata via the dane.gov.pl API, read 2026-12-15) | **Yes**, no attribution needed (credit the ministry anyway) |
| German first names | No national list (no central population register). City open data only, newborns' first names: Rostock 2012–2025 (CC0), NRW cities via Open.NRW (DL-Zero-DE 2.0 or CC BY 4.0, e.g. Bielefeld, Wuppertal, Dormagen), Berlin 2012–2016 (CC BY), Bremen top 100 (CC BY), Göttingen (CC BY), München (DL-BY-DE 2.0), Baden-Württemberg 2014–2018 (DL-BY-DE 2.0) — GovData CKAN API, 273 hits, read 2026-12-15 | Per dataset as listed | **Yes** with attribution where CC BY / DL-BY; newborns only, so older generations' names are missing. **No open surname list found** |
| Dutch names | Meertens Instituut: Nederlandse Voornamenbank (475,191 first names, BRP 1 Jan 2023, < 5 bearers hidden); Nederlandse Familienamenbank (with CBG; site refused automated access, 403) | **No open licence:** Meertens disclaimer (Nov 2018) forbids extracting or reusing a substantial part of the database without permission (database right); © KNAW / Meertens | **No, not without asking** the Meertens Instituut. No open name list found on data.overheid.nl |
| Swedish health words | Swedish MeSH (Karolinska Institutet Library), tab-separated files, April 2026 | "Data distribueras under CC0", credit KIB; MeSH itself is also under the US National Library of Medicine's terms (not read yet) | **Likely**, once NLM's terms are checked |
| Swedish health words | ICD-10-SE (E-hälsomyndigheten), PDF only | No licence stated | No, not without asking |
| Norwegian health words | ICD-10 Norwegian edition (Helsedirektoratet), xlsx and API | No licence stated on the page | No, not without asking |
| German health words | ICD-10-GM (BfArM) | Official work (UrhG § 5(2)); may be copied and distributed **unchanged** (§ 62) with BfArM's source text (§ 63); no advertising | **Possibly:** ship the unchanged file with the source text and build the word list from it when loading; needs a legal check |
| Finnish health words | FinMeSH (Duodecim) | Not found | Unknown |

## Health and absence word lists in the country packs (2026-12-15)

The user asked for health and absence word lists in every country scanning pack, with a new
rule category for each ("Go on with the Health word lists. Absense word lists, and add them one
by one to each language pack. Create a new type for Health and another for Absense.").

- **Categories:** `health` and `absence` (next to the existing `sick_leave`), in
  `RuleCategory.name_desc_map` and in the categories a pack may use. No migration: the rows are
  made when a pack that uses them is installed. Names translated into all ten shipped UI
  languages.
- **Rules:** `<cc>-health` and `<cc>-absence` in all 18 country packs (version 1.1.0); each is an
  `or` of regular expressions (at most 500 characters each), case-insensitive, matched at the
  start of a word with any ending. 16 languages: de, nl, fr, sv, nb, fi, pl, cs, sk, hu, it, es,
  lt, hr, sl, bg. Belgium uses Dutch, French and German; Luxembourg French and German; Finland
  Finnish and Swedish.
- **Source and licence:** the words were written by hand from general vocabulary, so no
  licensed list (MeSH, ICD-10 translations) is copied and nothing needs attribution. The
  licensed lists in the table above remain an option for longer lists later.
- **Pitfalls found while writing them** (each is a `no_match` sample in its rule, or the word
  is only matched in a longer phrase):

| Language | Left out or only in a phrase | Why |
|---|---|---|
| German | Sucht, Krebs alone, Diagnose, Abwesenheit | "er sucht" (searches); Krebs is a common surname; Diagnose is also technical; out-of-office replies |
| Dutch | diagnose, handicap alone | technical; golf |
| French | enceinte, diagnostic | also an enclosure or a loudspeaker; technical |
| Swedish | frånvaro alone, beroende alone | out-of-office replies; also "depending on" |
| Norwegian | slag alone, avhengig alone | also "kind, blow"; "depending on" |
| Finnish | syö- alone, raskas, raskauttava | syövät = "they eat"; heavy; aggravating |
| Polish | rak alone, guz, udarowy | rakieta (rocket); guzik (button); hammer drill |
| Czech, Slovak | závislost(ь) alone | also "dependency" in IT texts |
| Hungarian | rák alone, terhes alone, függőség alone | rákerül ("gets onto"); "burdensome"; "dependency" |
| Italian | disabilit- alone, malattia alone, aspettativa alone | disabilitare ("switch off"); too general; "expectation" |
| Spanish | embaraz- alone, minusvalía | embarazoso ("embarrassing"); capital loss |
| Lithuanian | vėžlys, negali, cukrinis alone | turtle; "cannot"; sugar beet |
| Croatian | rak alone, ovisnost alone, trud-, doznaka | "dependency"; trud = effort; a money transfer |
| Slovenian | rak alone, odvisnost alone, invalid alone | "dependency"; English "invalid" in system messages |
| Bulgarian | рак alone, увреждане alone | only "рак на …"; also damage to property |

- **Limits:** a word alone doesn't show whose health or absence it is, so findings need checking
  by hand; combining a word rule with an ID number or name rule in one scanner job finds the
  documents that matter most. Not checked by a native speaker yet: a review per language would
  catch missing common words and more double meanings.

## What a rule needs per country

1. **National ID number** — format and check digit (that is what the CPR rule does for Denmark),
   and the national law that restricts its use (GDPR art. 87). This matters most.
2. **Age of digital consent** (GDPR art. 8, 13–16) — relevant for findings about children.
3. **Extra special categories or restrictions** in national law (criminal data, art. 10;
   employee data, art. 88; health and genetic data, art. 9(4)).

## Laws, official sources and children's age

| Country | National law | Official source (gazette / database) | Child age (art. 8) | Status |
|---|---|---|---|---|
| Austria | Datenschutzgesetz (DSG), BGBl. I 165/1999 as amended by BGBl. I 120/2017 | ris.bka.gv.at | 14 (DSG § 4(4)) | sources agree |
| Belgium | Loi du 30 juillet 2018 relative à la protection des personnes physiques… (MB 5.9.2018) | ejustice.just.fgov.be (Moniteur belge) | 13 (art. 7) | checked (ejustice, consolidated 02-04-2026) |
| Bulgaria | Закон за защита на личните данни, amended DV 17/2019 (in force 2.3.2019) | dv.parliament.bg (Държавен вестник), lex.bg | 14 (art. 25c) | sources agree (dates differ between sources) |
| Croatia | Zakon o provedbi Opće uredbe o zaštiti podataka, NN 42/2018 | narodne-novine.nn.hr | 16 (art. 19) | sources agree |
| Cyprus | Law 125(I)/2018 | cylaw.org; Official Gazette (Επίσημη Εφημερίδα) | 14 (art. 8) | sources agree (law); age to check |
| Czechia | Zákon č. 110/2019 Sb., o zpracování osobních údajů | e-sbirka.cz | 15 (§ 7; current version from 1.11.2026) | checked |
| Denmark | Databeskyttelsesloven, lov nr. 502 af 23.5.2018 | retsinformation.dk | **15** (§ 6(2), since lov nr. 1783 af 28.12.2023; current text LBK nr. 289 af 08.03.2024) | checked |
| Estonia | Isikuandmete kaitse seadus, RT I, 04.01.2019, 11 | riigiteataja.ee | 13 (§ 8; version from 01.10.2026) | checked |
| Finland | Tietosuojalaki 1050/2018 | finlex.fi | 13 (§ 5) | sources agree |
| France | Loi n° 78-17 du 6 janvier 1978 (Informatique et Libertés), rewritten by ordonnance n° 2018-1125 | legifrance.gouv.fr | 15 (art. 45) | to check |
| Germany | Bundesdatenschutzgesetz (BDSG), BGBl. I 2017 S. 2097, plus 16 state laws | gesetze-im-internet.de | 16 (no national rule) | checked (no art. 8 section; last amended 3.7.2026) |
| Greece | Law 4624/2019, ΦΕΚ Α' 137/29.8.2019 | et.gr; DPA English translation at dpa.gr | 15 (art. 21) | sources agree; the DPA has said parts conflict with the GDPR |
| Hungary | 2011. évi CXII. törvény (Infotv.), amended 2018 and 2019 | njt.hu | 16 | sources agree (law text not found) |
| Ireland | Data Protection Act 2018 (No. 7 of 2018) | irishstatutebook.ie | 16 (s. 31) | checked (revisedacts.lawreform.ie, updated to 16 July 2026) |
| Italy | D.lgs. 196/2003 as amended by D.lgs. 101/2018 | normattiva.it, gazzettaufficiale.it | 14 (art. 2-quinquies; normattiva, updated 09.11.2026) | checked |
| Latvia | Fizisko personu datu apstrādes likums (21.6.2018) | likumi.lv | 13 (§ 33) | checked (likumi.lv, version 04.06.2021) |
| Lithuania | Asmens duomenų teisinės apsaugos įstatymas (as amended 2018, 2021) | e-tar.lt / e-seimas.lrs.lt | 14 (art. 6) | checked (official consolidated text, e-seimas) |
| Luxembourg | Loi du 1er août 2018 (CNPD and GDPR implementation) | legilux.public.lu | 16 (no national rule) | to check |
| Malta | Data Protection Act, Cap. 586, and S.L. 586.11 | legislation.mt | 13 (S.L. 586.11) | sources agree |
| Netherlands | Uitvoeringswet AVG (UAVG), Stb. 2018, 144 | wetten.overheid.nl | 16 (GDPR default; UAVG art. 5 covers only consent outside art. 8; version from 01.09.2026) | checked |
| Poland | Ustawa z dnia 10 maja 2018 r. o ochronie danych osobowych, Dz.U. 2018 poz. 1000 | isap.sejm.gov.pl, dziennikustaw.gov.pl | 16 (no national rule) | to check |
| Portugal | Lei n.º 58/2019, de 8 de agosto | diariodarepublica.pt | 13 (art. 16; the official site lists no amendments) | checked |
| Romania | Legea nr. 190/2018 | legislatie.just.ro | 16 (no national rule) | to check |
| Slovakia | Zákon č. 18/2018 Z. z. o ochrane osobných údajov | slov-lex.sk | 16 (§ 15; version from 18.08.2026) | checked |
| Slovenia | Zakon o varstvu osebnih podatkov (ZVOP-2), Uradni list RS 163/2022, in force 26.1.2023 | uradni-list.si, pisrs.si | 15 (art. 8) | checked (law, gazette); age to check |
| Spain | Ley Orgánica 3/2018 (LOPDGDD), BOE 294, 6.12.2018 | boe.es | 14 (art. 7) | checked (boe.es, consolidated 27/12/2025) |
| Sweden | Lag (2018:218) med kompletterande bestämmelser till EU:s dataskyddsförordning | svenskforfattningssamling.se, riksdagen.se | 13 (2 kap. 4 §) | checked (riksdagen.se, amended to SFS 2026:1589) |
| Iceland (EEA) | Lög nr. 90/2018 um persónuvernd og vinnslu persónuupplýsinga | althingi.is | 13 | sources agree (island.is) |
| Liechtenstein (EEA) | Datenschutzgesetz (DSG), LGBl. 2018 Nr. 272, LR 235.1 | gesetze.li | 16 (no national rule) | checked (law, gesetze.li); age to check |
| Norway (EEA) | Personopplysningsloven, LOV-2018-06-15-38 | lovdata.no | 13 (§ 5) — **proposal (2025) to raise to 15** | checked (Stortinget decision) |

## National ID numbers — first-pass references (not verified; see the verified table above)

| Country | Identifier | Format and check | Use restricted by |
|---|---|---|---|
| Denmark | CPR-nummer | DDMMYY-SSSS (existing rule) | databeskyttelsesloven § 11 |
| Sweden | Personnummer / samordningsnummer | YYMMDD-NNNC, Luhn check digit; samordningsnummer day + 60 | lag 2018:218, 3 kap. 10 § (checked: only when clearly justified) |
| Norway | Fødselsnummer / D-nummer | DDMMYY + 5 digits, two mod-11 check digits; D-nummer day + 40 | personopplysningsloven § 12 (checked) |
| Finland | Henkilötunnus | DDMMYY, century sign (+ - A–F, U–Y), NNN, mod-31 check character | tietosuojalaki § 29 |
| Iceland | Kennitala | DDMMYY + 2 digits + mod-11 check digit + century digit | Lög 90/2018 art. 13 |
| Estonia / Lithuania | Isikukood / asmens kodas | 11 digits, first digit gender + century, two-stage mod-11 check | to check |
| Latvia | Personas kods | DDMMYY-NNNNN (old, with check digit) or 32NNNN-NNNNN (from 2017, no date) | — |
| Poland | PESEL | 11 digits, date with month offset per century, weighted check digit | — |
| Czechia / Slovakia | Rodné číslo | YYMMDD/NNN(N), month + 50 for women, divisible by 11 (10-digit form) | Slovakia: § 78(4) |
| Germany | Steuer-ID (no general national ID number) | 11 digits, ISO 7064 mod 11,10 check digit | — (use of a universal ID was historically unconstitutional) |
| Austria | Sozialversicherungsnummer; bPK | 4 digits + DDMMYY, 3rd digit is a check digit | — |
| Netherlands | BSN | 9 digits, "11-proef" check | UAVG art. 46 (only where a law allows) |
| Belgium | Rijksregisternummer / numéro de registre national | YYMMDD-NNN-CC, mod-97 check (2000+ prefixed with 2) | law of 8 August 1983 (register), its own access rules |
| Luxembourg | Matricule | YYYYMMDD + NNN + 2 check digits (Luhn and Verhoeff) | — |
| France | NIR (numéro de sécurité sociale) | 13 digits + 2-digit key (97 − n mod 97); Corsica 2A/2B | loi 78-17, art. 30 and décret-cadre NIR |
| Italy | Codice fiscale | 16 characters, last one an odd/even-position check letter | — |
| Spain | DNI / NIE | 8 digits + letter (mod 23); NIE X/Y/Z + 7 digits + letter | — |
| Portugal | NIF; Cartão de Cidadão number | NIF 9 digits, mod-11 check | to check |
| Ireland | PPSN | 7 digits + 1–2 letters, weighted mod-23 check letter | Social Welfare Consolidation Act 2005, s. 262 |
| Greece | AMKA; ΑΦΜ | AMKA 11 digits starting DDMMYY, Luhn; ΑΦΜ 9 digits, check digit | — |
| Romania | CNP | 13 digits: sex/century, YYMMDD, county, NNN, weighted check | Legea 190/2018 art. 4 |
| Bulgaria | ЕГН | 10 digits YYMMDD (month + 20/+ 40 by century), weighted check | — |
| Croatia | OIB | 11 digits, ISO 7064 mod 11,10 check | — |
| Slovenia | EMŠO | 13 digits DDMMYYY + region + NNN + mod-11 check | ZVOP-2 |
| Hungary | Személyi azonosító; TAJ; adóazonosító jel | TAJ 9 digits with check digit; personal ID 11 digits | Act XX of 1996 (sectoral identifiers) |
| Cyprus, Malta, Liechtenstein | ID card numbers | Malta: digits + letter (M/G/A/P/L/H/B/Z); others to check | — |

"—" means no specific provision found yet, not that none exists. **Format and check algorithms
must be verified against the issuing authority's specification before a rule is written;**
the descriptions above are from known references, not from this pass.

## Licence for putting the texts in the repository (to confirm per country)

Official legislation is generally free of copyright in the EU/EEA (Berne Convention art. 2(4) lets
states exclude it, and most do), for example: Denmark (ophavsretsloven § 9), Germany (UrhG § 5),
Austria (UrhG § 7), Sweden (upphovsrättslagen 9 §), Norway (åndsverkloven § 14), France
(Légifrance data under Licence Ouverte). Translations, consolidations and annotations made by
publishers can still be protected, so only official gazette versions should be stored.

## Changes to watch

- **Norway:** public hearing (July 2025) on raising the age of consent from 13 to 15. Check
  lovdata.no for whether it was adopted.
- **Slovenia:** ZVOP-2 has been amended since 2022 (ZInfV-1, ZP-1L), per the PISRS consolidation.
- **Bulgaria:** amended again on 6.10.2023.
- **Liechtenstein:** DSG amended since the 2021 English translation.
- **Greece:** the Hellenic DPA said in 2020 that it won't apply provisions it considers in
  conflict with the GDPR.

## Official sites that can't be read automatically (updated 2026-12-10, in-app browser)

With the in-app browser, DK, CZ, SK, EE, IT, NL, PL and PT could be read (results above), and
in this pass also gazzettaufficiale.it, legilux.public.lu, insee.fr, interior.gob.es,
avoindata.suomi.fi, ssb.no and rvig.nl.
Still blocked:
- France: legifrance.gouv.fr shows a Cloudflare bot check (not tried again; the NIR key was
  confirmed on INSEE's own example instead, Corsica rule still secondary).
- Romania: legislatie.just.ro dropped every connection again (in-app browser refused the
  navigation; fetches got "socket hang up" twice per URL). The CNP check digit stays secondary.
- PDFs: neither the in-app browser nor the fetch tool extracts PDF text; the PDFs were read by
  running `pdftotext` on the copies the fetch tool cached (ANS INS référentiel, Agenzia 730
  specs, ELSTER IdNr spec, 20 OECD TIN sheets). Nothing was downloaded on purpose.
No challenge was bypassed and no unofficial copy was used instead.

## Next (in order of value for rules)

1. ~~Close the check-digit gaps from official sources~~ — done 2026-12-10: Germany (ELSTER
   spec), Italy (DM 1976 in the Gazzetta Ufficiale), Luxembourg (tax authority's TIN sheet),
   France (formula confirmed on INSEE's example). **Still secondary only:** France's Corsica
   2A/2B substitution, Romania's CNP check digit (legislatie.just.ro unreachable), Estonia
   (EVS 585 is paid). Retried 2026-12-15: Belgium and Hungary now official (see table);
   Portugal NIF structure official but no published algorithm; Slovenia tax-number weights not
   published; Romania: legislatie.just.ro still refuses the in-app browser.
2. ~~Download official test sets~~ — done 2026-12-10: RvIG set verified (1,027/1,031 pass;
   see Netherlands row). Finland has no public test file (900-series on request from DVV).
   A rule may skip numbers 900–999 in Finland and `9999…` BSNs as test data.
3. Name lists: ~~Finland~~ (DVV, CC BY 4.0), ~~Norway~~ (SSB, CC BY 4.0), Sweden done;
   ~~Poland~~ (PESEL lists, CC0) and ~~Germany~~ (city lists of newborns' first names only,
   CC0/DL-Zero/CC BY; no surnames) checked 2026-12-15. **Netherlands: no open list** —
   Meertens name banks need permission; ask them if Dutch names matter.
4. ~~Health and absence words per language~~ — done 2026-12-15: hand-written lists in all 18
   country packs (see "Health and absence word lists" above). Still open: longer lists from a
   licensed source (MeSH translations; check NLM's terms for Swedish MeSH first), other
   sensitive categories (religion, trade union, sexual orientation, criminal records) and a
   native-speaker review per language.
5. Address registers with open licences (Netherlands BAG, Finland DVV buildings, Norway
   Kartverket Matrikkel/adresser, Sweden Lantmäteriet — licences to check).
6. Context words per ID number, per language — first list below, to be extended.
7. ~~Remaining ID numbers~~ — done 2026-12-15. **Official:** Belgium (IBZ TI 000), Bulgaria
   (Наредба РД-02-20-9 art. 104), Slovenia EMŠO (Uredba 8/99), Hungary TAJ / tax ID / old personal
   number (Act XX of 1996 annexes), plus the German pension insurance number (VKVV § 2).
   **Secondary only:** Greece AMKA (official PDFs not readable), Austria VSNR, Ireland PPSN,
   Belgian bis numbers. Retry ideas: an OCR tool for the Greek FEK/KYA; Dachverband ELDA specs;
   Irish Revenue technical specs.

## Context words next to ID numbers (first list, 2026-12-10)

Words a rule can look for near the number (lower-case, to be matched like `CPRRule`'s "cpr").
These are the official names of the identifiers as used by the authorities cited above, plus
their usual abbreviations; frequency in real documents is not yet checked.

| Country | Words |
|---|---|
| Sweden | personnummer, pnr, person-nr, samordningsnummer, samordningsnr |
| Norway | fødselsnummer, fnr, personnummer, d-nummer, f.nr |
| Finland | henkilötunnus, hetu, sosiaaliturvatunnus, sotu, personbeteckning |
| Iceland | kennitala, kt. |
| Germany | steuer-id, steuerliche identifikationsnummer, identifikationsnummer, idnr, steuer-idnr, tin |
| Netherlands | bsn, burgerservicenummer, sofinummer, sofi-nummer |
| Poland | pesel, numer pesel |
| Czechia / Slovakia | rodné číslo, r.č., rč |
| Estonia | isikukood, ik |
| Lithuania | asmens kodas, a.k. |
| Latvia | personas kods, p.k. |
| France | nir, numéro de sécurité sociale, n° de sécurité sociale, numéro insee, n° ss, matricule ins |
| Italy | codice fiscale, c.f., cod. fisc. |
| Spain | dni, nif, nie, documento nacional de identidad |
| Luxembourg | matricule, numéro d'identification, numéro national, sozialversicherungsnummer |
| Romania | cnp, cod numeric personal |
| Croatia | oib, osobni identifikacijski broj |
| Portugal | nif, número de identificação fiscal, contribuinte |
| Belgium | rijksregisternummer, numéro de registre national, numéro national, nn, rrn, insz, niss, identificatienummer |
| Bulgaria | егн, единен граждански номер |
| Slovenia | emšo, emso, enotna matična številka občana, davčna številka |
| Hungary | taj, taj szám, társadalombiztosítási azonosító jel, adóazonosító jel, adóazonosító, személyi azonosító, személyi szám |
| Germany (pension) | rentenversicherungsnummer, versicherungsnummer, sozialversicherungsnummer, rvnr, sv-nummer |
| Greece | αμκα, α.μ.κ.α., αριθμός μητρώου κοινωνικής ασφάλισης, αφμ, α.φ.μ. |
| Austria | sozialversicherungsnummer, versicherungsnummer, svnr, sv-nr, vsnr |
| Ireland | pps number, ppsn, pps no, personal public service number |
