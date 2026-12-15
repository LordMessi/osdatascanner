# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Renders audit events as CSV or JSON Lines for export.

Every field of an event is exported, including its hashes, so that an export
can be checked against the chain later."""

import csv
import io
import json

from django.core.serializers.json import DjangoJSONEncoder

FIELDS = (
    "id", "chain", "sequence", "timestamp", "organization", "organization_name",
    "actor_type", "actor_id", "actor_name", "actor_ip", "action",
    "target_type", "target_id", "target_repr", "import_job",
    "changes", "context", "key_id", "prev_hash", "hash",
)

# A spreadsheet treats a cell starting with one of these as a formula, which
# someone who controls a value in the log (a username, a unit name from an
# import) could use to run commands on the computer of whoever opens the
# export. OWASP: "CSV Injection".
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def as_row(event) -> dict:
    row = {name: getattr(event, name) for name in FIELDS}
    row["timestamp"] = event.timestamp.isoformat()
    return row


def safe_cell(value) -> str:
    """Converts a value to a CSV cell that no spreadsheet will run as a
    formula."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True)
    text = str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def csv_lines(events):
    """Yields the export as CSV, one line at a time."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    def flush():
        line = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)
        return line

    # A byte order mark, so that spreadsheets read the file as UTF-8
    writer.writerow(FIELDS)
    yield "﻿" + flush()
    for event in events:
        row = as_row(event)
        writer.writerow([safe_cell(row[name]) for name in FIELDS])
        yield flush()


def jsonl_lines(events):
    """Yields the export as JSON Lines: one JSON object per event."""
    for event in events:
        yield json.dumps(as_row(event), cls=DjangoJSONEncoder, ensure_ascii=False) + "\n"
