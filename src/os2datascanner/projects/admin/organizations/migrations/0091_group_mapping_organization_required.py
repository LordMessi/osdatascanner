# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Roles linked to Entra groups without a sign-in provider (T57), step 2: every mapping has an
organisation now, the provider becomes optional, and a group is mapped once per organisation
and directory (before: once per provider, and an organisation has one provider per
directory, so no existing mappings clash)."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("organizations", "0090_group_mapping_organization"),
    ]

    operations = [
        migrations.AlterField(
            model_name="admingroupmapping",
            name="organization",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE, related_name="group_mappings",
                to="organizations.organization", verbose_name="organization"),
        ),
        migrations.AlterField(
            model_name="admingroupmapping",
            name="provider",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="group_mappings", to="organizations.adminsigninprovider",
                verbose_name="provider"),
        ),
        migrations.RemoveConstraint(
            model_name="admingroupmapping",
            name="one_mapping_per_group",
        ),
        migrations.AddConstraint(
            model_name="admingroupmapping",
            constraint=models.UniqueConstraint(
                fields=("organization", "directory", "group_id"),
                name="one_mapping_per_group_and_directory"),
        ),
    ]
