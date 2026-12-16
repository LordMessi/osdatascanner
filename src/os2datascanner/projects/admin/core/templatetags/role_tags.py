# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Shows roles by their own names, without the client prefix of their Django group."""

from django import template

from ..roles import role_label

register = template.Library()


@register.filter
def role_name(group):
    return role_label(group)
