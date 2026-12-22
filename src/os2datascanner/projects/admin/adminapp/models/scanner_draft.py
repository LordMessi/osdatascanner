# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import uuid

from django.conf import settings
from django.db import models


class ScannerDraft(models.Model):
    """A scanner job that someone started to set up and saved to finish later: what had been
    filled in, never passwords or files. It isn't a scanner job and nothing runs from it."""

    uuid = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="+")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE,
                                     related_name="+")
    scanner_type = models.CharField(max_length=32)
    name = models.CharField(max_length=256, blank=True)
    # {field name: [values as posted]}
    data = models.JSONField(default=dict, blank=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated",)

    def __str__(self):
        return self.name or self.scanner_type
