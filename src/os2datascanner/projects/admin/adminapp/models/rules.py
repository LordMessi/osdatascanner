# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

import structlog

from django.db import models
from django.db.models.signals import pre_save
# The category texts below are only marked for translation (gettext_noop) and translated when
# they're read, in the language of the request. Translating them in the dictionary itself fixed
# them in the language that was active when the module was imported.
from django.utils.translation import gettext, gettext_noop
from django.utils.translation import gettext_lazy as _
from django.dispatch import receiver
from model_utils.managers import InheritanceManager

from os2datascanner.engine2.rules.rule import Rule as E2Rule


logger = structlog.get_logger("adminapp")


class RuleCategory(models.Model):

    name_desc_map = {
        # Properties of the target scanned for
        "number_id": {
            "name": gettext_noop("number ID"),
            "description": gettext_noop("Rules for finding identification numbers.")
        },
        "names": {
            "name": gettext_noop("names"),
            "description": gettext_noop("Rules for finding human names.")
        },
        "addresses": {
            "name": gettext_noop("addresses"),
            "description": gettext_noop("Rules for finding physical addresses.")
        },
        "sick_leave": {
            "name": gettext_noop("sick leave"),
            "description": gettext_noop("Rules for finding messages about sick leave.")
        },
        "health": {
            "name": gettext_noop("health"),
            "description": gettext_noop("Rules for finding information about a person's "
                                        "health.")
        },
        "absence": {
            "name": gettext_noop("absence"),
            "description": gettext_noop("Rules for finding messages about absence from work.")
        },
        # Scanner types
        "sbsys": {
            "name": gettext_noop("SBSYS"),
            "description": gettext_noop("Rules specifically for SBSYS sources.")
        },
        # Languages
        "danish": {
            "name": gettext_noop("Danish"),
            "description": gettext_noop("Rules searching for Danish words or sentences.")
        },
        # Misc
        -1: {
            "name": None,
            "description": gettext_noop("No description available for this category.")
        }
    }

    identifier = models.CharField(
        max_length=256,
        verbose_name=_("identifier"),
        primary_key=True
    )

    @property
    def _map(self):
        return (self.name_desc_map[self.identifier]
                if self.identifier in self.name_desc_map
                else self.name_desc_map[-1])

    @property
    def name(self):
        return gettext(self._map["name"]) if self._map["name"] else self.identifier

    @property
    def description(self):
        return gettext(self._map["description"])

    def __str__(self):
        return self.name


class Rule(models.Model):
    objects = InheritanceManager()

    name = models.CharField(
        max_length=256,
        unique=True,
        null=False,
        verbose_name=_('name'),
    )

    organization = models.ForeignKey(
        'organizations.Organization',
        on_delete=models.CASCADE,
        related_name='rules',
        verbose_name=_('organization'),
        default=None,
        null=True,
    )

    description = models.TextField(
        verbose_name=_('description')
    )

    raw_rule = models.JSONField(
        verbose_name=_("Rule"),
        null=True, blank=True)

    categories = models.ManyToManyField(
        RuleCategory,
        verbose_name=_("categories"),
        related_name="rules"
    )

    # Rules installed by a scanning pack are system rules that the pack owns: read-only, and
    # only offered to organisations that have switched the pack on (T39)
    scan_pack = models.ForeignKey(
        "os2datascanner.ScanPack",
        on_delete=models.PROTECT,
        related_name="rules",
        verbose_name=_("scanning pack"),
        null=True, blank=True, default=None,
    )
    scan_pack_rule = models.CharField(
        max_length=64, blank=True, default="",
        verbose_name=_("rule in the scanning pack"),
    )

    @property
    def display_name(self):
        """The name used when displaying the regexrule on the web page."""
        return "Regel '%s'" % self.name

    def get_absolute_url(self):
        """Get the absolute URL for rules."""
        return '/rules/'

    def __str__(self):
        """Return the name of the rule."""
        return self.name

    def make_engine2_rule(self) -> E2Rule:
        """Construct an engine2 Rule corresponding to this Rule."""
        r = E2Rule.from_json_object(self.raw_rule)
        if not r._name:
            r._name = self.name
        return r

    @receiver(pre_save)
    def patch_references(sender, instance, *args, **kwargs):
        """Resolves any references present in the JSON representation of this
        Rule before it is saved.

        A reference is a dictionary containing a {"!ref": ?pk} key-value pair,
        where ?pk is an integer primary key of another Rule object. This pair
        will be deleted and replaced with the JSON representation of the Rule
        identified by ?pk.

        (Note that other keys in the reference dictionary will be preserved,
        and will overwrite keys in the other Rule's JSON representation.)

        A reference dictionary referring to a Rule not present in the database
        will cause a Django Rule.DoesNotExist exception to be raised."""
        if not isinstance(instance, Rule):
            return

        def do_patch_refs(o):
            match o:
                case {"!ref": identifier, **rest}:
                    logger.info(
                            "resolving Rule cross-reference",
                            instance=instance,
                            referenced_pk=identifier)
                    return Rule.objects.get(pk=identifier).raw_rule | rest
                case list():
                    return [do_patch_refs(el) for el in o]
                case dict():
                    return {key: do_patch_refs(val) for key, val in o.items()}
                case _:
                    return o

        instance.raw_rule = do_patch_refs(instance.raw_rule)
