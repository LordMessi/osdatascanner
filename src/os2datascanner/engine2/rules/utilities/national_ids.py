# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Checks for national identification numbers, for the checked-id rule (T39).

Each check takes the text a rule's pattern found and says whether it is a well-formed number:
right length, a possible date where the number holds one, and the right check digit(s). Only
algorithms confirmed from the issuing authority's own texts are here (see the source given for
each); scanning packs choose a check by name and can't add their own.

A check doesn't prove that a number was issued: it filters out most numbers that merely look
alike. Numbers with no date and a weak check (a 9- or 11-digit number passes by chance 1 time
in 10 or 11) still need context words in the rule."""

import datetime
import re
from dataclasses import dataclass
from typing import Callable

_NOT_DIGIT = re.compile(r"\D")


def _digits(text: str) -> str:
    return _NOT_DIGIT.sub("", text)


def _compact(text: str) -> str:
    """Upper case, without spaces, dots, hyphens and slashes."""
    return re.sub(r"[\s./\-]", "", text).upper()


def _is_date(year: int, month: int, day: int) -> bool:
    try:
        datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def _is_date_any_century(yy: int, month: int, day: int, centuries=(1800, 1900, 2000)) -> bool:
    return any(_is_date(c + yy, month, day) for c in centuries)


def luhn_valid(number: str) -> bool:
    """The Luhn (mod 10) check, with the check digit last."""
    total = 0
    for i, ch in enumerate(reversed(number)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def iso7064_mod11_10(number: str) -> int:
    """The check digit of ISO 7064 MOD 11,10 for the digits given (without the check digit)."""
    p = 10
    for ch in number:
        s = (int(ch) + p) % 10
        if s == 0:
            s = 10
        p = (2 * s) % 11
    check = 11 - p
    return 0 if check == 10 else check


_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6), (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8), (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2), (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4), (9, 8, 7, 6, 5, 4, 3, 2, 1, 0))
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9), (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2), (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0), (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5), (7, 0, 4, 6, 9, 1, 3, 2, 5, 8))
_VERHOEFF_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_check_digit(number: str) -> int:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[(i + 1) % 8][int(ch)]]
    return _VERHOEFF_INV[c]


def _weighted(digits: str, weights) -> int:
    return sum(int(d) * w for d, w in zip(digits, weights))


# --- the checks, by country --------------------------------------------------------------

def se_personnummer(text: str) -> bool:
    """Sweden, personnummer and samordningsnummer (day + 60). Luhn over the 10 digits,
    confirmed on all of Skatteverket's ~44 600 official test numbers. The century isn't in the
    number, so the date must be possible in some century."""
    d = _digits(text)
    if len(d) == 12:
        d = d[2:]
    if len(d) != 10:
        return False
    month, day = int(d[2:4]), int(d[4:6])
    if day > 60:
        day -= 60
    return _is_date_any_century(int(d[0:2]), month, day) and luhn_valid(d)


_NO_W1 = (3, 7, 6, 1, 8, 9, 4, 5, 2)
_NO_W2 = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)


def no_fodselsnummer(text: str) -> bool:
    """Norway, fødselsnummer and D-nummer (day + 40). Two check digits (Skatteetaten, "Nytt
    fødselsnummer fra 2032"): k1 = 11 − r1 today, or 12/13/14 − r1 for numbers from 2032;
    neither check digit may be 10. Synthetic test numbers (month + 80) are refused."""
    d = _digits(text)
    if len(d) != 11:
        return False
    day, month = int(d[0:2]), int(d[2:4])
    if day > 40:
        day -= 40
    if not _is_date_any_century(int(d[4:6]), month, day):
        return False
    r1 = _weighted(d[:9], _NO_W1) % 11
    allowed = set()
    for c in (11, 12, 13, 14):
        k = c - r1
        if k > 10:
            k -= 11
        if k != 10:
            allowed.add(k)
    if int(d[9]) not in allowed:
        return False
    k2 = 11 - _weighted(d[:10], _NO_W2) % 11
    if k2 == 11:
        k2 = 0
    return k2 != 10 and k2 == int(d[10])


_FI_CHECK = "0123456789ABCDEFHJKLMNPRSTUVWXY"
_FI_CENTURY = {"+": 1800, "-": 1900, "Y": 1900, "X": 1900, "W": 1900, "V": 1900, "U": 1900,
               "A": 2000, "B": 2000, "C": 2000, "D": 2000, "E": 2000, "F": 2000}


def fi_henkilotunnus(text: str) -> bool:
    """Finland, henkilötunnus `DDMMYY` + century sign + `NNN` + check character (DVV): the 9
    digits mod 31. Individual numbers 900–999 are test codes, never issued, and are refused."""
    t = text.strip().upper()
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})([+\-YXWVUABCDEF])(\d{3})([0-9A-Y])", t)
    if not m:
        return False
    dd, mm, yy, sign, nnn, check = m.groups()
    if not _is_date(_FI_CENTURY[sign] + int(yy), int(mm), int(dd)):
        return False
    if not 2 <= int(nnn) <= 899:
        return False
    return _FI_CHECK[int(dd + mm + yy + nnn) % 31] == check


def _de_digit_pattern_ok(first10: str) -> bool:
    counts = {c: first10.count(c) for c in set(first10)}
    repeated = [c for c, n in counts.items() if n > 1]
    if len(repeated) != 1 or counts[repeated[0]] > 3:
        return False
    return repeated[0] * 3 not in first10


def de_steuer_id(text: str) -> bool:
    """Germany, Steuer-Identifikationsnummer (ELSTER, "Prüfung der Steuer- und
    Steueridentifikationsnummer", §2.2): ISO 7064 MOD 11,10; in the first 10 digits exactly one
    digit occurs two or three times, never three in a row. A leading 0 marks a test number and
    is refused."""
    d = _digits(text)
    if len(d) != 11 or d[0] == "0":
        return False
    return _de_digit_pattern_ok(d[:10]) and iso7064_mod11_10(d[:10]) == int(d[10])


def de_rentenversicherungsnummer(text: str) -> bool:
    """Germany, Versicherungsnummer der Rentenversicherung (VKVV § 2): area, DDMMYY, initial
    letter, serial, check digit. The letter becomes its 2-digit position in the alphabet; the
    12 digits × 2 1 2 5 7 1 2 1 2 1 2 1, cross sum of each product, total mod 10. Birth dates
    may be unproven, so only the month is checked."""
    t = _compact(text)
    m = re.fullmatch(r"(\d{8})([A-Z])(\d{2})(\d)", t)
    if not m:
        return False
    first8, letter, serial, check = m.groups()
    if not 1 <= int(first8[4:6]) <= 12:
        return False
    digits = first8 + f"{ord(letter) - ord('A') + 1:02d}" + serial
    total = sum(sum(int(c) for c in str(int(d) * w))
                for d, w in zip(digits, (2, 1, 2, 5, 7, 1, 2, 1, 2, 1, 2, 1)))
    return total % 10 == int(check)


def nl_bsn(text: str) -> bool:
    """Netherlands, burgerservicenummer (RvIG, Logisch Ontwerp BSN): the "elfproef",
    9·s0 + 8·s1 + … + 2·s7 − 1·s8 divisible by 11. 8-digit numbers get a leading zero."""
    d = _digits(text)
    if len(d) == 8:
        d = "0" + d
    if len(d) != 9 or d == "000000000":
        return False
    return (_weighted(d[:8], range(9, 1, -1)) - int(d[8])) % 11 == 0


_PL_CENTURY = {0: 1900, 20: 2000, 40: 2100, 60: 2200, 80: 1800}


def pl_pesel(text: str) -> bool:
    """Poland, PESEL (gov.pl, "Czym jest numer PESEL"): weights 1-3-7-9-1-3-7-9-1-3, check =
    (10 − last digit of the sum) mod 10; the month carries the century (+80, +0, +20, +40, +60)."""
    d = _digits(text)
    if len(d) != 11:
        return False
    month = int(d[2:4])
    offset = month - (month - 1) % 20 - 1 if month else -1
    if offset not in _PL_CENTURY:
        return False
    if not _is_date(_PL_CENTURY[offset] + int(d[0:2]), month - offset, int(d[4:6])):
        return False
    return (10 - _weighted(d[:10], (1, 3, 7, 9, 1, 3, 7, 9, 1, 3)) % 10) % 10 == int(d[10])


def _rodne_cislo(text: str, month_offsets) -> bool:
    d = _digits(text)
    if len(d) != 10:
        return False  # 9-digit numbers (before 1954) have no check
    yy, month, day = int(d[0:2]), int(d[2:4]), int(d[4:6])
    real_month = next((month - o for o in month_offsets if 1 <= month - o <= 12), None)
    if real_month is None:
        return False
    year = 1900 + yy if yy >= 54 else 2000 + yy
    return _is_date(year, real_month, day) and int(d) % 11 == 0


def cz_rodne_cislo(text: str) -> bool:
    """Czechia, rodné číslo with 10 digits (zákon 133/2000 Sb. § 13): divisible by 11; month
    + 50 for women, + 20 (men) / + 70 (women) when a day's numbers run out."""
    return _rodne_cislo(text, (0, 50, 20, 70))


def sk_rodne_cislo(text: str) -> bool:
    """Slovakia, rodné číslo with 10 digits (zákon 301/1995 Z. z. § 2): divisible by 11; month
    + 50 for women."""
    return _rodne_cislo(text, (0, 50))


def fr_nir(text: str) -> bool:
    """France, NIR with its key (INSEE example, Courrier des statistiques N8): key = 97 −
    (13-digit number mod 97). Corsica's 2A/2B become 19/18 before the division (secondary
    sources only)."""
    t = _compact(text)
    m = re.fullmatch(r"([12])(\d{2})(\d{2})(\d{2}|2A|2B)(\d{3})(\d{3})(\d{2})", t)
    if not m:
        return False
    sex, yy, mm, dept, commune, order, key = m.groups()
    month = int(mm)
    if not (1 <= month <= 12 or month == 20 or 30 <= month <= 42 or 50 <= month <= 99):
        return False
    if order == "000":
        return False
    dept_number = {"2A": "19", "2B": "18"}.get(dept, dept)
    number = int(sex + yy + mm + dept_number + commune + order)
    return 97 - number % 97 == int(key)


_IT_ODD = {**dict(zip("0123456789", (1, 0, 5, 7, 9, 13, 15, 17, 19, 21))),
           **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                      (1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12, 14,
                       16, 10, 22, 25, 24, 23)))}
_IT_EVEN = {**{str(i): i for i in range(10)},
            **{chr(ord("A") + i): i for i in range(26)}}
_IT_MONTHS = "ABCDEHLMPRST"
_IT_OMOCODIA = dict(zip("LMNPQRSTUV", "0123456789"))
_IT_NUMERIC_POSITIONS = (6, 7, 9, 10, 12, 13, 14)


def it_codice_fiscale(text: str) -> bool:
    """Italy, codice fiscale of a person (DM 23 dicembre 1976 artt. 2–7): 16 characters, the
    last a check letter computed from the others with the odd/even tables of art. 7. Digits
    may be replaced by letters (omocodia, art. 6)."""
    t = text.strip().upper()
    if not re.fullmatch(r"[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z]"
                        r"[0-9LMNPQRSTUV]{3}[A-Z]", t):
        return False
    plain = list(t)
    for i in _IT_NUMERIC_POSITIONS:
        plain[i] = _IT_OMOCODIA.get(plain[i], plain[i])
    if t[8] not in _IT_MONTHS:
        return False
    day = int("".join(plain[9:11]))
    if day > 40:
        day -= 40
    if not _is_date(2000, _IT_MONTHS.index(t[8]) + 1, day):  # 2000 is a leap year
        return False
    total = sum(_IT_ODD[c] if i % 2 == 0 else _IT_EVEN[c] for i, c in enumerate(t[:15]))
    return chr(ord("A") + total % 26) == t[15]


def it_codice_fiscale_numerico(text: str) -> bool:
    """Italy, 11-digit codice fiscale (entities, and provisional codes for persons; DM 1976
    art. 9): a Luhn check. The same form as the partita IVA, so a rule needs context words."""
    d = _digits(text)
    return len(d) == 11 and luhn_valid(d)


_ES_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def es_dni_nie(text: str) -> bool:
    """Spain, DNI/NIF (8 digits + letter) and NIE (X, Y or Z + 7 digits + letter; X→0, Y→1,
    Z→2): number mod 23 gives the letter (Ministerio del Interior)."""
    t = _compact(text)
    m = re.fullmatch(r"([XYZ]\d{7}|\d{8})([A-Z])", t)
    if not m:
        return False
    number, letter = m.groups()
    number = {"X": "0", "Y": "1", "Z": "2"}.get(number[0], number[0]) + number[1:]
    return _ES_LETTERS[int(number) % 23] == letter


def lt_asmens_kodas(text: str) -> bool:
    """Lithuania, asmens kodas (Lithuanian tax authority, OECD TIN sheet): first digit sex and
    century, YYMMDD, then a two-stage mod 11 check."""
    d = _digits(text)
    if len(d) != 11 or d[0] not in "123456":
        return False
    century = {"1": 1800, "2": 1800, "3": 1900, "4": 1900, "5": 2000, "6": 2000}[d[0]]
    if not _is_date(century + int(d[1:3]), int(d[3:5]), int(d[5:7])):
        return False
    r = _weighted(d[:10], (1, 2, 3, 4, 5, 6, 7, 8, 9, 1)) % 11
    if r == 10:
        r = _weighted(d[:10], (3, 4, 5, 6, 7, 8, 9, 1, 2, 3)) % 11
        if r == 10:
            r = 0
    return r == int(d[10])


def hr_oib(text: str) -> bool:
    """Croatia, OIB (Croatian tax administration, OECD TIN sheet): ISO 7064 MOD 11,10."""
    d = _digits(text)
    return len(d) == 11 and iso7064_mod11_10(d[:10]) == int(d[10])


def hu_taj(text: str) -> bool:
    """Hungary, TAJ number (Act XX of 1996, annex): digits in odd positions × 3, even × 7, sum
    mod 10 is the 9th digit."""
    d = _digits(text)
    if len(d) != 9:
        return False
    return sum(int(c) * (3 if i % 2 == 0 else 7) for i, c in enumerate(d[:8])) % 10 == int(d[8])


def hu_adoazonosito_jel(text: str) -> bool:
    """Hungary, tax identification number (Act XX of 1996, annex): 10 digits starting with 8;
    digits 1–9 × weights 1…9, sum mod 11 is the 10th digit."""
    d = _digits(text)
    if len(d) != 10 or d[0] != "8":
        return False
    r = _weighted(d[:9], range(1, 10)) % 11
    return r != 10 and r == int(d[9])


def hu_szemelyi_azonosito(text: str) -> bool:
    """Hungary, personal identification number (Act XX of 1996, annex): sex/century digit,
    YYMMDD, serial, check digit; weights 1…10 for people born before 1997, reversed after, so
    both are tried."""
    d = _digits(text)
    if len(d) != 11 or d[0] not in "12345678":
        return False
    if not _is_date_any_century(int(d[1:3]), int(d[3:5]), int(d[5:7])):
        return False
    check = int(d[10])
    forward = _weighted(d[:10], range(1, 11)) % 11
    backward = _weighted(d[:10], range(10, 0, -1)) % 11
    return (forward != 10 and forward == check) or (backward != 10 and backward == check)


def si_emso(text: str) -> bool:
    """Slovenia (and the JMBG of other former Yugoslav republics), EMŠO (Uredba o načinu
    določanja osebne identifikacijske številke, art. 4): DDMMYYY + register + serial + check;
    weights 7 6 5 4 3 2 7 6 5 4 3 2, check = 11 − (sum mod 11), 0 when the remainder is 0, and
    a remainder of 1 is never issued."""
    d = _digits(text)
    if len(d) != 13:
        return False
    yyy = int(d[4:7])
    year = 1000 + yyy if yyy >= 800 else 2000 + yyy
    if not _is_date(year, int(d[2:4]), int(d[0:2])):
        return False
    r = _weighted(d[:12], (7, 6, 5, 4, 3, 2, 7, 6, 5, 4, 3, 2)) % 11
    if r == 1:
        return False
    return (0 if r == 0 else 11 - r) == int(d[12])


def be_rijksregisternummer(text: str) -> bool:
    """Belgium, national register number (IBZ instruction TI 000): YYMMDD + serial + 2 check
    digits = 97 − (9-digit number mod 97), with a "2" in front for people born from 2000.
    Month and day may be 00 for incomplete dates; serial 001–998."""
    d = _digits(text)
    if len(d) != 11:
        return False
    month, day, serial = int(d[2:4]), int(d[4:6]), int(d[6:9])
    if month > 12 or day > 31 or not 1 <= serial <= 998:
        return False
    if month and day and not _is_date_any_century(int(d[0:2]), month, day, (1900, 2000)):
        return False
    check = int(d[9:11])
    return check in (97 - int(d[:9]) % 97, 97 - int("2" + d[:9]) % 97)


def bg_egn(text: str) -> bool:
    """Bulgaria, ЕГН (Наредба № РД-02-20-9, art. 104): YYMMDD (month + 20 before 1900, + 40
    from 2000), serial, check = digits 1–9 × 2 4 8 5 10 9 7 3 6, sum mod 11; 10 gives 0."""
    d = _digits(text)
    if len(d) != 10:
        return False
    yy, month, day = int(d[0:2]), int(d[2:4]), int(d[4:6])
    if 1 <= month <= 12:
        year = 1900 + yy
    elif 21 <= month <= 32:
        year, month = 1800 + yy, month - 20
    elif 41 <= month <= 52:
        year, month = 2000 + yy, month - 40
    else:
        return False
    if not _is_date(year, month, day):
        return False
    r = _weighted(d[:9], (2, 4, 8, 5, 10, 9, 7, 3, 6)) % 11
    return (0 if r == 10 else r) == int(d[9])


def lu_matricule(text: str) -> bool:
    """Luxembourg, national identification number (Administration des contributions directes,
    OECD TIN sheet): 13 digits, birth date YYYYMMDD first; the 12th digit is a Luhn check and
    the 13th a Verhoeff check, both over the first 11 digits."""
    d = _digits(text)
    if len(d) != 13:
        return False
    if not _is_date(int(d[0:4]), int(d[4:6]), int(d[6:8])):
        return False
    return luhn_valid(d[:11] + d[11]) and verhoeff_check_digit(d[:11]) == int(d[12])


def dk_bankkonto(text: str) -> bool:
    """Denmark, bank account number: a four-digit registration number (reg.nr.) and an account
    number of up to ten digits. There's no check digit all banks use, so this only checks the
    form: the reg.nr. and the account number apart (6 to 10 digits; run together, 10 digits
    can be a CPR number) and neither all zeros. Rules using it should need words close by."""
    parts = text.replace("-", " ").split()
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return False
    reg, account = parts
    return len(reg) == 4 and 6 <= len(account) <= 10 and int(reg) > 0 and int(account) > 0


@dataclass(frozen=True)
class Check:
    name: str
    country: str
    label: str
    function: Callable[[str], bool]
    # False for a check of the number's form only, as some numbers have no check digit
    check_digit: bool = True


CHECKS = {c.name: c for c in (
    Check("se_personnummer", "SE", "Swedish personnummer", se_personnummer),
    Check("no_fodselsnummer", "NO", "Norwegian fødselsnummer", no_fodselsnummer),
    Check("fi_henkilotunnus", "FI", "Finnish henkilötunnus", fi_henkilotunnus),
    Check("de_steuer_id", "DE", "German tax ID (Steuer-ID)", de_steuer_id),
    Check("de_rentenversicherungsnummer", "DE", "German pension insurance number",
          de_rentenversicherungsnummer),
    Check("nl_bsn", "NL", "Dutch BSN", nl_bsn),
    Check("pl_pesel", "PL", "Polish PESEL", pl_pesel),
    Check("cz_rodne_cislo", "CZ", "Czech rodné číslo", cz_rodne_cislo),
    Check("sk_rodne_cislo", "SK", "Slovak rodné číslo", sk_rodne_cislo),
    Check("fr_nir", "FR", "French NIR", fr_nir),
    Check("it_codice_fiscale", "IT", "Italian codice fiscale", it_codice_fiscale),
    Check("it_codice_fiscale_numerico", "IT", "Italian 11-digit codice fiscale",
          it_codice_fiscale_numerico),
    Check("es_dni_nie", "ES", "Spanish DNI/NIE", es_dni_nie),
    Check("lt_asmens_kodas", "LT", "Lithuanian asmens kodas", lt_asmens_kodas),
    Check("hr_oib", "HR", "Croatian OIB", hr_oib),
    Check("hu_taj", "HU", "Hungarian TAJ number", hu_taj),
    Check("hu_adoazonosito_jel", "HU", "Hungarian tax ID", hu_adoazonosito_jel),
    Check("hu_szemelyi_azonosito", "HU", "Hungarian personal number", hu_szemelyi_azonosito),
    Check("si_emso", "SI", "Slovenian EMŠO", si_emso),
    Check("be_rijksregisternummer", "BE", "Belgian national register number",
          be_rijksregisternummer),
    Check("bg_egn", "BG", "Bulgarian ЕГН", bg_egn),
    Check("lu_matricule", "LU", "Luxembourg national identification number", lu_matricule),
    Check("dk_bankkonto", "DK", "Danish bank account number", dk_bankkonto, check_digit=False),
)}
