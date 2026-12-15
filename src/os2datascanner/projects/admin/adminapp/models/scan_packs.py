# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Installed scanning packs and the organisations that have switched them on (T39)."""

from django.db import models
from django.utils.translation import gettext_lazy as _


class ScanPack(models.Model):
    """A scanning pack installed with `django-admin scan_pack install`, or one that comes with
    OSdatascanner (built_in, installed by migrate). Its rules are system rules (Rule.scan_pack
    points here), shown only to organisations that switch it on."""

    identifier = models.CharField(max_length=64, primary_key=True,
                                  verbose_name=_("identifier"))
    name = models.CharField(max_length=100, verbose_name=_("name"))
    version = models.CharField(max_length=40, verbose_name=_("version"))
    made_for = models.CharField(max_length=40, verbose_name=_("made for"))
    country = models.CharField(max_length=2, blank=True, verbose_name=_("country"))
    sha256 = models.CharField(max_length=64, verbose_name=_("SHA-256"))
    installed_at = models.DateTimeField(auto_now=True, verbose_name=_("installed"))
    sources = models.JSONField(default=list, blank=True, verbose_name=_("sources"))
    # Built-in packs come with OSdatascanner and are installed by migrate (T41)
    built_in = models.BooleanField(default=False, verbose_name=_("built in"))
    # The signed file the pack was installed from, byte for byte, so it can be exported to
    # another installation (T42). Empty for built-in packs and packs installed before T42.
    file = models.BinaryField(null=True, blank=True, editable=False,
                              verbose_name=_("pack file"))

    class Meta:
        verbose_name = _("scanning pack")
        verbose_name_plural = _("scanning packs")
        ordering = ("name",)

    def __str__(self):
        return f"{self.name} {self.version}"


class ScanPackActivation(models.Model):
    """An organisation has switched a scanning pack on: its rules are offered there."""

    pack = models.ForeignKey(ScanPack, on_delete=models.CASCADE, related_name="activations",
                             verbose_name=_("scanning pack"))
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE,
                                     related_name="scan_pack_activations",
                                     verbose_name=_("organization"))
    enabled_at = models.DateTimeField(auto_now_add=True, verbose_name=_("switched on"))

    class Meta:
        verbose_name = _("scanning pack switched on")
        verbose_name_plural = _("scanning packs switched on")
        constraints = [models.UniqueConstraint(fields=("pack", "organization"),
                                               name="scan_pack_once_per_organization")]

    def __str__(self):
        return f"{self.pack_id} for {self.organization_id}"


class PendingPack(models.Model):
    """A pack file uploaded on the Packages page and tested, but not imported yet (T42). The
    report is what the test found; only a passed test of these exact bytes can be imported.
    Pending packs are deleted when imported, and after a day."""

    KINDS = (("scan", "scan"), ("language", "language"))

    kind = models.CharField(max_length=10, choices=KINDS)
    file_name = models.CharField(max_length=200, blank=True)
    data = models.BinaryField()
    sha256 = models.CharField(max_length=64)
    report = models.JSONField(default=dict)
    uploaded_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL,
                                    related_name="+")
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-uploaded_at",)

    @property
    def passed(self) -> bool:
        return bool(self.report.get("ok"))

    def __str__(self):
        return f"{self.kind} pack {self.file_name} ({self.sha256[:12]})"
