# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Removes audit events that are older than the retention decided for their
organisation. Organisations with no retention decided keep all their events.
Run daily (see docker/admin/crontab)."""

from django.core.management.base import BaseCommand, CommandError

from ...purge import DEFAULT_BATCH_SIZE, purge_all


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument(
                "--dry-run",
                action="store_true",
                help="only report how many events would be removed")
        parser.add_argument(
                "--chain",
                action="append",
                default=None,
                help="a chain to purge (an organisation UUID, or 'global');"
                     " may be given several times. Defaults to all chains")
        parser.add_argument(
                "--batch-size",
                type=int,
                default=DEFAULT_BATCH_SIZE,
                help="the most events to remove in one transaction")

    def handle(self, *args, dry_run, chain, batch_size, **kwargs):
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1")

        results = purge_all(batch_size=batch_size, dry_run=dry_run, organizations=chain)
        verb = "would remove" if dry_run else "removed"
        for result in results:
            if result.refused:
                self.stdout.write(
                        f"{result.chain}: NOT PURGED, the chain fails"
                        f" verification: {result.refused}")
            else:
                self.stdout.write(
                        f"{result.chain}: {verb} {result.purged} events"
                        f" (retention {result.retention_days} days)")

        refused = [r for r in results if r.refused]
        if refused:
            raise CommandError(
                    f"{len(refused)} audit chain(s) were not purged because they"
                    " fail verification; run audit_verify")
