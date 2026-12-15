# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Moves every audit chain on to the current audit key after a key rotation.
Also runs automatically after `migrate`."""

from django.core.management.base import BaseCommand

from ...rotation import rotate_all


class Command(BaseCommand):
    help = __doc__

    def handle(self, *args, **kwargs):
        rotations = rotate_all()
        for rotation in rotations:
            note = (f" (it failed verification first: {rotation.problem})"
                    if rotation.problem else "")
            self.stdout.write(f"{rotation.chain}: moved on from key {rotation.from_key!r}{note}")
        self.stdout.write(f"{len(rotations)} chain(s) moved to the current key")
