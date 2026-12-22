# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import models


class SetupProgress(models.Model):
    """Where someone got to in a setup wizard, so that it can be resumed. Only that: whether a
    step is done is read from what it sets up."""

    # "installation", or "customer:<organisation UUID>"
    key = models.CharField(max_length=64, unique=True)
    step = models.CharField(max_length=32, blank=True)
    skipped = models.JSONField(default=list, blank=True)
    updated = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.key}: {self.step}"
