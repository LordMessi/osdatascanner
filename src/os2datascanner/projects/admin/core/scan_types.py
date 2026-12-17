# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Which kinds of scanner job a user may create (T61). A customer's scan types are set on the
Customers page; its administrators can only create scanner jobs of the kinds switched on.
Superusers aren't limited. Scanner jobs that already exist keep running and can be changed."""


def may_create(user, scanner_type: str) -> bool:
    if user.is_superuser:
        return True
    admin = getattr(user, "administrator_for", None)
    if admin is None:
        # Without a customer the user can't see any organisation to create a job in anyway
        return True
    return admin.client.allows_scanner_type(scanner_type)
