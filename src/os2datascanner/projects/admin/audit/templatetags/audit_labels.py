# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

from django import template

from ..labels import action_label as _action_label

register = template.Library()


@register.filter
def action_label(action):
    """The readable name of an audit action, e.g. "Role given" for "role.granted"."""
    return _action_label(action)
