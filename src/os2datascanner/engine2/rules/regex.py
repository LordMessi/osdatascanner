# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from typing import Iterator, Optional

import regex

from .. import settings as engine2_settings
from .rule import Rule, SimpleTextRule
from .utilities.context import make_context
from .utilities.properties import RulePrecedence, RuleProperties


class RegexTimeoutError(TimeoutError):
    """A regular expression took longer than REGEX_TIMEOUT_SECONDS on one text. The matcher
    reports it as a problem with that file; the scan goes on."""


def regex_timeout() -> float | None:
    """The longest a regular expression may run on one text, in seconds (None: no limit)."""
    seconds = float(getattr(engine2_settings, "REGEX_TIMEOUT_SECONDS", 0) or 0)
    return seconds if seconds > 0 else None


def finditer_limited(pattern, text: str):
    """pattern.finditer(text), stopped with RegexTimeoutError when it runs too long (a badly
    written pattern can otherwise backtrack for hours on one file)."""
    timeout = regex_timeout()
    try:
        yield from pattern.finditer(text, timeout=timeout)
    except TimeoutError as e:
        raise RegexTimeoutError(
                f"the regular expression {pattern.pattern[:80]!r} took longer than"
                f" {timeout:g} seconds, so this file was not fully checked") from e


@Rule.register_class
class RegexRule(SimpleTextRule):
    type_label = "regex"
    eq_properties = ("_expression",)
    properties = RuleProperties(
        precedence=RulePrecedence.RIGHT,
        standalone=True)

    def __init__(self, expression: str, **super_kwargs):
        super().__init__(**super_kwargs)
        self._expression = expression
        # The regex library (compatible with re), because it can stop a slow pattern
        self._compiled_expression = regex.compile(expression)

    @property
    def presentation_raw(self) -> str:
        return 'regular expression matching "{0}"'.format(self._expression)

    def match(self, content: str) -> Optional[Iterator[dict]]:
        if content is None:
            return

        for match in finditer_limited(self._compiled_expression, content):
            low, high = match.span()
            yield {
                "match": match.string[match.start(): match.end()],
                **make_context(match, content),
            }

    def get_censor_intervals(self, context):
        for m in finditer_limited(self._compiled_expression, context):
            any_valid_span = False
            for i in range(len(m.groups())):
                if m.span(i+1) != (-1, -1):
                    yield m.span(i+1)
                    any_valid_span = True
            if not any_valid_span:
                yield m.span()

    def to_json_object(self) -> dict:
        return super().to_json_object() | {
            "expression": self._expression,
        }

    @classmethod
    def _get_constructor_kwargs(cls, obj):
        return super()._get_constructor_kwargs(obj) | {
            "expression": obj["expression"],
        }
