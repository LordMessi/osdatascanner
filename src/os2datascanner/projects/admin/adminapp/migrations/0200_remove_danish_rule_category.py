# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Rule categories say what kind of information a rule finds, not which language or country
it is for, so the "danish" category goes. Rules keep their other categories; a rule of the
Denmark pack that only had "danish" is put in "number_id". Scanner jobs are not affected: they
choose rules, not categories."""

from django.db import migrations

DANISH = "danish"


def remove_danish(apps, schema_editor):
    RuleCategory = apps.get_model("os2datascanner", "RuleCategory")
    Rule = apps.get_model("os2datascanner", "Rule")
    danish = RuleCategory.objects.filter(identifier=DANISH).first()
    if danish is None:
        return
    number_id, _ = RuleCategory.objects.get_or_create(identifier="number_id")
    for rule in Rule.objects.filter(categories=danish):
        rule.categories.remove(danish)
        if (not rule.categories.exists()
                and rule.scan_pack_id == "denmark"):
            rule.categories.add(number_id)
    danish.delete()


def restore_danish(apps, schema_editor):
    RuleCategory = apps.get_model("os2datascanner", "RuleCategory")
    RuleCategory.objects.get_or_create(identifier=DANISH)


class Migration(migrations.Migration):

    dependencies = [
        ("os2datascanner", "0199_pack_files"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="rulecategory",
            options={"verbose_name": "rule category",
                     "verbose_name_plural": "rule categories"},
        ),
        migrations.AlterModelOptions(
            name="scanpackactivation",
            options={"verbose_name": "scanning pack switched on",
                     "verbose_name_plural": "scanning packs switched on"},
        ),
        migrations.RunPython(remove_danish, restore_danish),
    ]
