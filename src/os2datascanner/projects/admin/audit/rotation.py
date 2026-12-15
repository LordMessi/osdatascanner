# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Moves every audit chain on to the current key after a key rotation (T15).

Each chain whose last event was signed with another key gets an
`audit.key_rotated` event, signed with the current key. It links to the last
event signed with the old key, so nothing before it can be rewritten with the
old key, and verification refuses old-key events after it. Until a chain has
this event, its end could still be forged with the old key, which is why
verification fails for such chains."""

from typing import NamedTuple, Optional
from uuid import UUID

import structlog
from django.db import transaction

from .keys import key_id as current_key_id
from .models import AuditEvent
from .recorder import GLOBAL_CHAIN, Actor, OrganizationRef, lock_chain, record
from .verify import verify_chain

logger = structlog.get_logger("audit")

ROTATED = "audit.key_rotated"
ROTATOR = Actor.system("audit_rotate_key")


class Rotation(NamedTuple):
    chain: str
    from_key: str
    # The problem verification found before the rotation, if any
    problem: str = ""


def _organization(chain: str, name: str) -> Optional[OrganizationRef]:
    if chain == GLOBAL_CHAIN:
        return None
    return OrganizationRef(UUID(chain), name)


def rotate_chain(chain: str, current: str) -> Optional[Rotation]:
    with transaction.atomic():
        lock_chain(chain)
        last = (AuditEvent.objects.filter(chain=chain).order_by("-sequence")
                .values("sequence", "key_id", "organization_name").first())
        if last is None or last["key_id"] == current:
            return None
        # Rotating a chain that fails verification still matters (its end
        # could be forged with the old key until it's rotated), but the
        # problem is recorded in the checkpoint and logged, so that the new
        # key isn't taken to vouch for it
        verified = verify_chain(chain, current=last["key_id"])
        record(ROTATED, actor=ROTATOR,
               organization=_organization(chain, last["organization_name"]),
               context={"from_key": last["key_id"], "to_key": current,
                        "last_old_key_event": last["sequence"],
                        "verified_before": verified.ok,
                        "problem": verified.problem})
    if not verified.ok:
        logger.error("audit chain failed verification before its key rotation",
                     chain=chain, problem=verified.problem, sequence=verified.sequence)
    logger.warning("audit chain moved to a new key", chain=chain,
                   from_key=last["key_id"], to_key=current)
    return Rotation(chain, last["key_id"], verified.problem)


def rotate_all() -> list[Rotation]:
    """Moves every chain that isn't on the current key on to it. Does
    nothing (and is cheap) when every chain already is."""
    current = current_key_id()
    return [rotation for chain in chains_to_rotate()
            if (rotation := rotate_chain(chain, current)) is not None]


def chains_to_rotate(using="default") -> list[str]:
    """The chains whose last event isn't signed with the current key. (Read
    from the chain heads, as every chain with events has one, rather than
    from all events, as this runs in a system check.)"""
    from .models import AuditChainHead
    current = current_key_id()
    pending = []
    for chain in AuditChainHead.objects.using(using).values_list("chain", flat=True):
        last = (AuditEvent.objects.using(using).filter(chain=chain).order_by("-sequence")
                .values_list("key_id", flat=True).first())
        if last is not None and last != current:
            pending.append(chain)
    return pending
