# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django.db import models
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.fields import UUIDField

from os2datascanner.projects.admin.import_services.models import Imported
from os2datascanner.core_organizational_structure.models import Position as Core_Position
from os2datascanner.core_organizational_structure.models import \
    PositionSerializer as Core_PositionSerializer
from .broadcasted_mixin import Broadcasted


class GroupRelation(models.TextChoices):
    MEMBER = "member", _("member")
    OWNER = "owner", _("owner")
    OWNER_AND_MEMBER = "owner_and_member", _("owner and member")


class RoleSource(models.TextChoices):
    OWNERS = "owners", _("owner of the group")
    LEADER_GROUP = "leader_group", _("member of the leader group")
    OWNERS_AND_LEADER_GROUP = "owners_and_leader_group", _(
            "owner of the group and member of the leader group")
    DPO_GROUP = "dpo_group", _("member of the DPO group")


@Broadcasted.register
class Position(Core_Position, Imported):
    """ Core logic lives in the core_organizational_structure app.
        Additional specific logic can be implemented here. """

    # Only kept in the admin module (and not sent to the report module):
    # what the account is in the Microsoft Graph group behind the unit, and
    # why an imported leader or DPO position exists
    group_relation = models.CharField(
        max_length=24, choices=GroupRelation.choices, blank=True, default="",
        verbose_name=_("relation to the group"))
    role_source = models.CharField(
        max_length=32, choices=RoleSource.choices, blank=True, default="",
        verbose_name=_("role given because"))


class PositionSerializer(Core_PositionSerializer):
    from ..models.account import Account
    from ..models.organizational_unit import OrganizationalUnit

    account = serializers.PrimaryKeyRelatedField(
        queryset=Account.objects.all(),
        required=True,
        allow_null=False,
        # This will properly serialize uuid.UUID to str:
        pk_field=UUIDField(format='hex_verbose'))

    unit = serializers.PrimaryKeyRelatedField(
        queryset=OrganizationalUnit.objects,
        required=True,
        allow_null=False,
        # This will properly serialize uuid.UUID to str:
        pk_field=UUIDField(format='hex_verbose'))

    class Meta(Core_PositionSerializer.Meta):
        model = Position


Position.serializer_class = PositionSerializer
