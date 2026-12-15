# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Checks that the audit log's hash chains haven't been tampered with."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...recorder import Actor, record
from ...verify import all_chains, verify_chain


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument(
                "--chain",
                action="append",
                default=None,
                help="a chain to check (an organisation UUID, or 'global');"
                     " may be given several times. Defaults to all chains")

    def handle(self, *args, chain=None, **kwargs):
        chains = chain or all_chains()
        results = [verify_chain(c) for c in chains]

        for result in results:
            if result.ok:
                self.stdout.write(f"{result.chain}: OK ({result.checked} events)")
            else:
                self.stdout.write(
                        f"{result.chain}: FAILED at event {result.sequence}"
                        f" after {result.checked} good events: {result.problem}")

        failed = [r for r in results if not r.ok]

        # Checking the log is itself worth recording, not least so that it's
        # visible when it last happened and what it found
        with transaction.atomic():
            record(
                    "audit.verified",
                    actor=Actor.system("audit_verify"),
                    context={
                        "chains": len(results),
                        "failed": [
                            {"chain": r.chain, "sequence": r.sequence,
                             "problem": r.problem}
                            for r in failed],
                    })

        if failed:
            raise CommandError(f"{len(failed)} audit chain(s) failed verification")
