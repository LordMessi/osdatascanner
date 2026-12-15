# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""National ID checks and the checked-id rule (T39). The valid numbers are the issuing
authorities' own examples where they publish one, otherwise numbers with a birth date in the
future, so no person can have them."""

import pytest

from ..rules.checked_id import CheckedIdRule
from ..rules.rule import Rule
from ..rules.utilities.national_ids import CHECKS, iso7064_mod11_10, luhn_valid

VALID = [
    # Form only (no check digit), so obviously made-up numbers:
    ("dk_bankkonto", "1234 0000000001"),
    ("dk_bankkonto", "1234-000001"),
    ("se_personnummer", "19121212-1212"),          # Skatteverket's test person
    ("se_personnummer", "121212+1212"),
    ("no_fodselsnummer", "31123999935"),
    ("fi_henkilotunnus", "131052-308T"),           # DVV's example
    ("fi_henkilotunnus", "311299A0029"),
    ("de_steuer_id", "86095742719"),
    ("de_rentenversicherungsnummer", "15 070649 C 103"),
    ("nl_bsn", "999990019"),                       # RvIG test range
    ("pl_pesel", "02070803628"),                   # gov.pl's example
    ("cz_rodne_cislo", "531231/1004"),
    ("sk_rodne_cislo", "536231/1009"),
    ("fr_nir", "1 21 12 77 131 232 50"),           # INSEE's example
    ("it_codice_fiscale", "RSSMRA80A01H501U"),
    ("it_codice_fiscale_numerico", "06363391001"),  # the Agenzia delle Entrate's own code
    ("es_dni_nie", "12345678Z"),                   # Ministerio del Interior's example
    ("es_dni_nie", "X1234567L"),
    ("lt_asmens_kodas", "33309240064"),            # Lithuanian tax authority's samples
    ("lt_asmens_kodas", "10101010005"),
    ("hr_oib", "12345678903"),
    ("hu_taj", "123456788"),
    ("hu_adoazonosito_jel", "8123456786"),
    ("hu_szemelyi_azonosito", "39912311004"),
    ("si_emso", "0101006500006"),
    ("be_rijksregisternummer", "42.01.22.051-81"),  # IBZ TI 000 examples
    ("be_rijksregisternummer", "40 00 01 001-33"),
    ("be_rijksregisternummer", "99.12.31-001.97"),
    ("bg_egn", "9952311007"),
    ("lu_matricule", "2099123110051"),
]

INVALID = [
    ("dk_bankkonto", "0000 1234567"),  # reg.nr. all zeros
    ("dk_bankkonto", "1234 0000000"),  # account all zeros
    ("dk_bankkonto", "1234 12345"),  # account too short
    ("dk_bankkonto", "12345678901"),  # run together: may be a CPR number
    ("fi_henkilotunnus", "010181-900C"),       # a test code (900–999): never issued
    ("fi_henkilotunnus", "131052-308U"),
    ("de_steuer_id", "02476291358"),           # ELSTER's test ID (leading 0)
    ("de_steuer_id", "11111111111"),           # digit pattern not allowed
    ("nl_bsn", "999999245"),                   # RvIG's deliberate negative test
    ("pl_pesel", "02070803629"),
    ("pl_pesel", "02130803628"),               # month 13
    ("cz_rodne_cislo", "531231/1005"),
    ("fr_nir", "1 21 12 77 131 232 51"),
    ("it_codice_fiscale", "RSSMRA80A01H501V"),
    ("es_dni_nie", "12345678A"),
    ("be_rijksregisternummer", "40 00 00 955-81"),  # the typo in TI 000
    ("no_fodselsnummer", "31123999936"),
    ("se_personnummer", "19121212-1213"),
    ("se_personnummer", "19121312-1212"),          # month 13
    ("lu_matricule", "2099123110052"),
    ("bg_egn", "9952311008"),
    ("si_emso", "0101006500007"),
]


@pytest.mark.parametrize("check, number", VALID)
def test_valid_numbers_pass(check, number):
    assert CHECKS[check].function(number)


@pytest.mark.parametrize("check, number", INVALID)
def test_invalid_numbers_fail(check, number):
    assert not CHECKS[check].function(number)


def test_every_check_has_a_valid_example():
    assert {c for c, _ in VALID} == set(CHECKS)


def test_the_shared_algorithms():
    assert luhn_valid("79927398713")
    assert not luhn_valid("79927398710")
    assert iso7064_mod11_10("1234567890") == 3


class TestCheckedIdRule:

    def test_only_numbers_that_pass_the_check_match(self):
        rule = CheckedIdRule(r"\b(?P<id>\d{11})\b", "pl_pesel")
        found = [m["match"] for m in rule.match("PESEL 02070803628, not 02070803629")]
        assert found == ["02070803628"]

    def test_context_words_are_required_when_given(self):
        rule = CheckedIdRule(r"\b(?P<id>\d{9})\b", "nl_bsn", context_words=["BSN"])
        assert list(rule.match("Uw bsn is 999990019."))
        assert not list(rule.match("Order 999990019 is sent."))

    def test_censoring_covers_the_number(self):
        rule = CheckedIdRule(r"\bDNI (?P<id>\d{8}[A-Z])\b", "es_dni_nie")
        assert list(rule.get_censor_intervals("x DNI 12345678Z")) == [(6, 15)]

    def test_round_trip_through_json(self):
        rule = CheckedIdRule(r"\b(?P<id>\d{11})\b", "hr_oib", context_words=["OIB"])
        again = Rule.from_json_object(rule.to_json_object())
        assert again == rule
        assert again.to_json_object()["context_words"] == ["oib"]

    def test_an_unknown_check_is_refused(self):
        with pytest.raises(ValueError, match="unknown check"):
            Rule.from_json_object({"type": "checked-id", "expression": "x", "check": "zz"})

    def test_says_whether_it_checks_a_check_digit(self):
        pesel = CheckedIdRule(r"(?P<id>\d{11})", "pl_pesel")
        account = CheckedIdRule(r"(?P<id>\d{4} \d{6,10})", "dk_bankkonto")
        assert pesel.presentation_raw.endswith("(with check digit)")
        assert account.presentation_raw.endswith("(form checked)")
