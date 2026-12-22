# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Word and name lists that come with scanning packs (T39), and the rules that use them.

A list is too large to travel with a scan, so it is a file in SCAN_PACK_DIR, which the engine
workers have read-only access to. It is named after its own SHA-256, and a rule refers to it by
that: a list that is missing or changed is an error (the file is reported as a problem), never an
empty list that silently finds nothing. A new version of a pack adds files and leaves the old
ones, so scans that are already queued still find theirs."""

import hashlib
import json
import os
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .. import settings as engine2_settings
from .name import NameRule
from .rule import Rule
from .utilities.properties import RulePrecedence, RuleProperties
from .wordlists import OrderedWordlistRule

SHA256 = re.compile(r"[0-9a-f]{64}")

# Lists that aren't in SCAN_PACK_DIR yet: those of a pack that is being checked
_provided: ContextVar[dict] = ContextVar("provided_pack_lists", default={})
# Lists already read and verified by this process, by their SHA-256
_cache: dict[str, frozenset] = {}


class PackListError(ValueError):
    """A scanning pack's list can't be used."""


def list_path(directory, sha256: str) -> Path:
    return Path(directory) / "lists" / f"{sha256}.jsonl"


def parse_list(data: bytes) -> frozenset:
    """The entries of a list: one JSON string on each line; lines starting with # are
    comments."""
    try:
        entries = [json.loads(line) for line in data.decode("utf-8").split("\n")
                   if line.strip() and not line.startswith("#")]
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        raise PackListError("the list is not one JSON string per line") from e
    if not all(isinstance(e, str) for e in entries):
        raise PackListError("the list is not one JSON string per line")
    return frozenset(entries)


@contextmanager
def provided_lists(files: dict[str, bytes]):
    """Makes lists, given by their SHA-256, usable while a pack is checked."""
    token = _provided.set(_provided.get() | files)
    try:
        yield
    finally:
        _provided.reset(token)


def load_list(reference: dict) -> frozenset:
    """The entries of the referenced list, from a verified copy, or PackListError."""
    sha256, name = reference.get("sha256"), str(reference.get("dataset", ""))[:80]
    if not isinstance(sha256, str) or not SHA256.fullmatch(sha256):
        raise PackListError(f"the list {name!r} is not referred to by its SHA-256")
    if sha256 in _cache:
        return _cache[sha256]
    data = _provided.get().get(sha256)
    keep = data is None  # a pack that is only being checked isn't kept in memory
    if data is None:
        directory = getattr(engine2_settings, "SCAN_PACK_DIR", "")
        if not directory:
            raise PackListError(f"the list {name!r} can't be read: SCAN_PACK_DIR is not set")
        try:
            data = list_path(directory, sha256).read_bytes()
        except OSError as e:
            raise PackListError(f"the list {name!r} is not in SCAN_PACK_DIR") from e
    if hashlib.sha256(data).hexdigest() != sha256:
        raise PackListError(f"the list {name!r} in SCAN_PACK_DIR has been changed")
    entries = parse_list(data)
    if keep:
        _cache[sha256] = entries
    return entries


def store_list(directory, data: bytes) -> str:
    """Writes a list to SCAN_PACK_DIR under its SHA-256, in one step, so a worker never reads
    half a file. Returns the SHA-256."""
    sha256 = hashlib.sha256(data).hexdigest()
    path = list_path(directory, sha256)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{sha256}.{os.getpid()}")
    try:
        partial.write_bytes(data)
        partial.chmod(0o644)  # the workers run as other users
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)
    return sha256


def reference(obj) -> dict:
    """The {"dataset", "sha256"} of a list reference in a rule."""
    if not isinstance(obj, dict):
        raise PackListError("a list reference must have a dataset and its SHA-256")
    return {"dataset": str(obj.get("dataset", "")), "sha256": str(obj.get("sha256", ""))}


@Rule.register_class
class PackWordlistRule(OrderedWordlistRule):
    """Finds the words of a scanning pack's list. Matches are not case-sensitive.

    It is a type of its own, so that a worker without pack lists refuses the rule instead of
    looking for a word list of the same name among its own."""
    type_label = "pack-wordlist"
    eq_properties = ("_dataset", "_sha256")
    properties = RuleProperties(precedence=RulePrecedence.RIGHT, standalone=False)

    def __init__(self, dataset: str, sha256: str, **super_kwargs):
        # OrderedWordlistRule.__init__ reads a list that comes with OSdatascanner: skip it
        super(OrderedWordlistRule, self).__init__(**super_kwargs)
        self._dataset = dataset
        self._sha256 = sha256
        self._compiled_expr = re.compile(r"\w+", re.IGNORECASE | re.DOTALL)

    @property
    def _wordlists(self) -> frozenset:
        return frozenset(w.lower() for w in load_list(
                {"dataset": self._dataset, "sha256": self._sha256}))

    def match(self, content: str):
        words = self._wordlists  # once per text: it can be large
        if content is None:
            return
        for m in self._compiled_expr.finditer(content):
            if m.group().lower() in words:
                begin, end = m.span()
                yield {
                    "match": m.group(),
                    "offset": begin,
                    "context": content[max(begin - 50, 0):min(end + 50, len(content))],
                    "context_offset": min(begin, 50)
                }

    def get_censor_intervals(self, context):
        try:
            words = self._wordlists
        except PackListError:
            # Which words to hide is unknown: hide everything
            return [(0, len(context))]
        return [m.span() for m in self._compiled_expr.finditer(context)
                if m.group().lower() in words]

    def to_json_object(self) -> dict:
        return super().to_json_object() | {"sha256": self._sha256}

    @classmethod
    def _get_constructor_kwargs(cls, obj):
        return super()._get_constructor_kwargs(obj) | {"sha256": obj["sha256"]}


class PackNameRule(NameRule):
    """NameRule with first and last names from a scanning pack's lists instead of the Danish
    ones."""
    type_label = "pack-name"
    eq_properties = ("_first", "_last", "_expansive")

    def __init__(self, first_names: dict, last_names: dict, expansive=False, **super_kwargs):
        super().__init__(expansive=bool(expansive), **super_kwargs)
        self._first = tuple(sorted(reference(first_names).items()))
        self._last = tuple(sorted(reference(last_names).items()))

    def _load_datasets(self):
        if self.first_names is None:
            last = {n.upper() for n in load_list(dict(self._last))}
            self.first_names = {n.upper() for n in load_list(dict(self._first))}
            self.last_names = last

    def to_json_object(self):
        return super().to_json_object() | {
            "first_names": dict(self._first),
            "last_names": dict(self._last),
        }

    @staticmethod
    @Rule.json_handler(type_label)
    def from_json_object(obj):
        return PackNameRule(
                first_names=obj["first_names"], last_names=obj["last_names"],
                expansive=obj.get("expansive", False), name=obj.get("name"),
                synthetic=obj.get("synthetic", False))
