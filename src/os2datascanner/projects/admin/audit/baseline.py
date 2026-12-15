# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Records what an organisation looked like before auditing began.

Existing installations already have units, accounts, leaders, DPOs and
universal DPOs that were set up before the audit log existed. Without a record
of that starting point, the first audit events couldn't be interpreted ("who
was a DPO before this change?"). Each organisation therefore gets one
`audit.baseline` event -- a full snapshot -- as the first event in its chain.
This runs automatically after `migrate`, and does nothing for organisations
whose chain has already started."""

from django.db import transaction

from .models import AuditEvent
from .recorder import Actor, record

BASELINE_ACTION = "audit.baseline"


def record_baselines(actor: Actor = Actor.system("audit_baseline")) -> int:
    """Records a baseline for every organisation whose audit chain hasn't
    started yet, and returns how many were recorded."""
    from ..organizations.models import Organization

    recorded = 0
    for org in Organization.objects.order_by("pk"):
        with transaction.atomic():
            # Checked inside the transaction (and the recorder then locks the
            # chain), so two processes can't both record a baseline
            if AuditEvent.objects.filter(chain=str(org.pk)).exists():
                continue
            record(BASELINE_ACTION, actor=actor, organization=org, target=org,
                   context=snapshot(org))
            recorded += 1
    return recorded


def snapshot(org) -> dict:
    """Returns the organisation's structure and roles as plain JSON: every
    unit, every account, every position (employee, manager and DPO) and every
    universal DPO."""
    from ..organizations.models import Account, OrganizationalUnit, Position

    units = OrganizationalUnit.objects.filter(organization=org).order_by("pk")
    accounts = Account.objects.filter(organization=org).order_by("pk")
    positions = Position.objects.filter(account__organization=org).order_by(
            "unit_id", "account_id", "role")

    return {
        "units": [
            {"id": str(u.pk), "name": u.name,
             "parent": str(u.parent_id) if u.parent_id else None,
             "imported": u.imported, "hidden": u.hidden}
            for u in units],
        "accounts": [
            {"id": str(a.pk), "username": a.username,
             "imported": a.imported, "is_universal_dpo": a.is_universal_dpo}
            for a in accounts],
        "positions": [
            {"unit": str(p.unit_id), "account": str(p.account_id),
             "role": p.role, "imported": p.imported}
            for p in positions],
        "universal_dpos": [
            str(pk) for pk in accounts.filter(
                    is_universal_dpo=True).values_list("pk", flat=True)],
        "import_service": _import_service_type(org),
    }


def _import_service_type(org):
    # Only the kind of import service: its configuration (with secrets
    # redacted) is audited separately when configuration auditing is added
    service = getattr(org, "importservice", None)
    if service is None:
        return None
    for subclass in ("ldapconfig", "msgraphconfiguration",
                     "os2moconfiguration", "googleworkspaceconfig"):
        if hasattr(service, subclass):
            return subclass
    return type(service).__name__
