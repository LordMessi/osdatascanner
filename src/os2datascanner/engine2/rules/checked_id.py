# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The checked-id rule: a regular expression whose matches must also pass a named check (check
digit, possible date) from utilities.national_ids. Scanning packs use it for national ID
numbers; they choose a check by name and can't bring their own code."""

from typing import Iterator, Optional

import regex

from .regex import finditer_limited
from .rule import Rule, SimpleTextRule
from .utilities.context import make_context
from .utilities.national_ids import CHECKS
from .utilities.properties import RulePrecedence, RuleProperties

# How far from a match a context word may be, in characters, on either side
DEFAULT_CONTEXT_DISTANCE = 50
MAX_CONTEXT_DISTANCE = 500


@Rule.register_class
class CheckedIdRule(SimpleTextRule):
    type_label = "checked-id"
    eq_properties = ("_expression", "_check", "_context_words", "_context_distance")
    properties = RuleProperties(
        precedence=RulePrecedence.RIGHT,
        standalone=True)

    def __init__(self, expression: str, check: str, context_words=(),
                 context_distance: int = DEFAULT_CONTEXT_DISTANCE, **super_kwargs):
        super().__init__(**super_kwargs)
        if check not in CHECKS:
            raise ValueError(f"unknown check {check!r}; this version knows"
                             f" {', '.join(sorted(CHECKS))}")
        if not 0 < int(context_distance) <= MAX_CONTEXT_DISTANCE:
            raise ValueError(f"context_distance must be between 1 and {MAX_CONTEXT_DISTANCE}")
        self._expression = expression
        self._check = check
        self._context_words = tuple(w.casefold() for w in context_words)
        self._context_distance = int(context_distance)
        self._compiled_expression = regex.compile(expression)
        self._has_id_group = "id" in self._compiled_expression.groupindex

    @property
    def presentation_raw(self) -> str:
        check = CHECKS[self._check]
        return f"{check.label} ({'with check digit' if check.check_digit else 'form checked'})"

    def _span(self, match):
        return match.span("id") if self._has_id_group else match.span()

    def _context_ok(self, content: str, low: int, high: int) -> bool:
        if not self._context_words:
            return True
        near = content[max(low - self._context_distance, 0):
                       high + self._context_distance].casefold()
        return any(word in near for word in self._context_words)

    def match(self, content: str) -> Optional[Iterator[dict]]:
        if content is None:
            return
        check = CHECKS[self._check].function
        for match in finditer_limited(self._compiled_expression, content):
            low, high = self._span(match)
            candidate = content[low:high]
            if not check(candidate) or not self._context_ok(content, low, high):
                continue
            yield {
                "match": candidate,
                **make_context((low, high), content),
            }

    def get_censor_intervals(self, context):
        check = CHECKS[self._check].function
        for match in finditer_limited(self._compiled_expression, context):
            low, high = self._span(match)
            if check(context[low:high]):
                yield (low, high)

    def to_json_object(self) -> dict:
        obj = super().to_json_object() | {
            "expression": self._expression,
            "check": self._check,
        }
        if self._context_words:
            obj["context_words"] = list(self._context_words)
            obj["context_distance"] = self._context_distance
        return obj

    @classmethod
    def _get_constructor_kwargs(cls, obj):
        return super()._get_constructor_kwargs(obj) | {
            "expression": obj["expression"],
            "check": obj["check"],
            "context_words": obj.get("context_words", ()),
            "context_distance": obj.get("context_distance", DEFAULT_CONTEXT_DISTANCE),
        }
