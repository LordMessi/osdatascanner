# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Regular expressions in rules can't run for ever (T39 step 1)."""

import time

import pytest

from .. import settings as engine2_settings
from ..conversions.types import OutputType
from ..rules.cpr import CPRRule
from ..rules.regex import RegexRule, RegexTimeoutError, regex_timeout
from ..rules.rule import Rule

# Backtracks exponentially on a run of "a"s that doesn't end the text
SLOW_PATTERN = r"(a|aa)+$"
SLOW_TEXT = "a" * 60 + "b"


@pytest.fixture
def short_limit(monkeypatch):
    monkeypatch.setattr(engine2_settings, "REGEX_TIMEOUT_SECONDS", 0.5, raising=False)


def test_a_slow_pattern_is_stopped(short_limit):
    rule = RegexRule(SLOW_PATTERN)
    started = time.monotonic()
    with pytest.raises(RegexTimeoutError, match="took longer than 0.5 seconds"):
        list(rule.match(SLOW_TEXT))
    assert time.monotonic() - started < 5


def test_the_matcher_gets_an_error_it_reports_as_a_problem(short_limit):
    # message_received turns any exception from try_match into a ProblemMessage for the file
    rule = RegexRule(SLOW_PATTERN)
    with pytest.raises(TimeoutError):
        rule.try_match({OutputType.Text.value: SLOW_TEXT})


def test_ordinary_patterns_still_match_and_censor(short_limit):
    rule = RegexRule(r"(\d{4})-\d{4}")
    matches = list(rule.match("call 1234-5678 or 8765-4321"))
    assert [m["match"] for m in matches] == ["1234-5678", "8765-4321"]
    assert list(rule.get_censor_intervals("x 1234-5678")) == [(2, 6)]


def test_existing_rules_load_from_json_as_before():
    rule = Rule.from_json_object({"type": "regex", "expression": r"[Tt]est\w*"})
    assert [m["match"] for m in rule.match("A test and Testing")] == ["test", "Testing"]


def test_the_cpr_rule_still_finds_numbers(short_limit):
    matches = list(CPRRule(modulus_11=False, ignore_irrelevant=False).match(
            "CPR: 111111-1118"))
    assert matches


@pytest.mark.parametrize("value, expected", [(0, None), (None, None), (30, 30.0)])
def test_zero_means_no_limit(monkeypatch, value, expected):
    monkeypatch.setattr(engine2_settings, "REGEX_TIMEOUT_SECONDS", value, raising=False)
    assert regex_timeout() == expected


def test_the_default_limit():
    assert engine2_settings.REGEX_TIMEOUT_SECONDS == 60
