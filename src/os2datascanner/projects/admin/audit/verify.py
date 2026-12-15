# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Checks that audit hash chains are intact."""

from typing import NamedTuple, Optional

from .chain import GENESIS_HASH, compute_hash, hashes_match
from .keys import get_verification_keys, key_id as current_key_id
from .models import AuditChainHead, AuditEvent


# The action of the checkpoint events the retention purge leaves behind
PURGED = "audit.purged"


def chain_start(chain: str) -> tuple[int, str]:
    """Returns the sequence number of the first event a chain should still
    have, and the hash that event should link to: the start of the chain, or
    the point up to which the retention purge last removed events.

    The purge records that point in a checkpoint event in the same chain.
    The checkpoint is itself signed and verified like any other event, so
    someone who can only reach the database can neither forge one to cover
    up removed events nor change one without that being noticed."""
    start = (1, GENESIS_HASH)
    for sequence, context in AuditEvent.objects.filter(
            chain=chain, action=PURGED).values_list("sequence", "context"):
        through = context.get("purged_through")
        last_hash = context.get("last_purged_hash")
        # The purge records its checkpoint after the events it removed, so a
        # real checkpoint always comes after the range it covers. Requiring
        # that also means that verification, which starts just after the
        # range, reaches the checkpoint and checks its signature: a row
        # inserted before the range (the database allows inserts) can't make
        # verification skip events without being checked itself
        if (isinstance(through, int) and isinstance(last_hash, str)
                and sequence > through and through + 1 > start[0]):
            start = (through + 1, last_hash)
    return start


class ChainResult(NamedTuple):
    chain: str
    ok: bool
    checked: int
    # If not ok: a description of the first problem found, and the sequence
    # number where it was found
    problem: str = ""
    sequence: Optional[int] = None


def all_chains() -> list[str]:
    """Returns the name of every chain that has a head or any events."""
    chains = set(AuditChainHead.objects.values_list("chain", flat=True))
    chains.update(AuditEvent.objects.values_list("chain", flat=True).distinct())
    return sorted(chains)


class KeyOrder:
    """Follows which key a chain is signed with: once a chain has moved on
    from a key, it may never go back to it (T15)."""

    def __init__(self):
        self.current: Optional[str] = None
        self.left_behind: set[str] = set()

    def allows(self, key_id: str) -> bool:
        if key_id == self.current:
            return True
        if key_id in self.left_behind:
            return False
        if self.current is not None:
            self.left_behind.add(self.current)
        self.current = key_id
        return True


def verify_chain(chain: str, keys: Optional[dict[str, bytes]] = None,
                 current: Optional[str] = None) -> ChainResult:
    """Walks through one chain in order and checks that every event's
    sequence number follows on from the last one, that it links to the hash
    of the event before it, that its own hash is correct, and that the chain
    ends where its head says it does.

    After a key rotation (T15) it also checks that no event is signed with a
    key the chain had already moved on from, and that the chain ends on the
    current key `current`: together they mean that a retired key can't be
    used to add or change anything after the chain's rotation checkpoint."""
    keys = keys if keys is not None else get_verification_keys()
    current = current if current is not None else current_key_id()

    def fail(problem, sequence=None, checked=0):
        return ChainResult(chain, False, checked, problem, sequence)

    expected_sequence, expected_prev = chain_start(chain)
    checked = 0
    key_order = KeyOrder()
    events = AuditEvent.objects.filter(
            chain=chain, sequence__gte=expected_sequence).order_by("sequence")
    for event in events.iterator(chunk_size=2000):
        if event.sequence != expected_sequence:
            return fail(
                    f"expected event {expected_sequence}, found"
                    f" {event.sequence}: events are missing",
                    event.sequence, checked)
        if not hashes_match(event.prev_hash, expected_prev):
            return fail(
                    "event doesn't link to the hash of the event before it",
                    event.sequence, checked)
        if not key_order.allows(event.key_id):
            return fail(
                    f"event was signed with key {event.key_id!r}, which the"
                    " chain had already moved on from", event.sequence, checked)
        key = keys.get(event.key_id)
        if key is None:
            return fail(
                    f"event was signed with unknown key {event.key_id!r}",
                    event.sequence, checked)
        if not hashes_match(
                event.hash, compute_hash(key, event.prev_hash, event.hash_payload())):
            return fail(
                    "event's contents don't match its hash: it has been"
                    " changed", event.sequence, checked)

        checked += 1
        expected_sequence, expected_prev = event.sequence + 1, event.hash

    last = expected_sequence - 1
    problem = (_head_problem(chain, checked, last, expected_prev)
               or _key_problem(key_order.current, current, last))
    if problem:
        return fail(*problem, checked)
    return ChainResult(chain, True, checked)


def _head_problem(chain, checked, last, last_hash):
    """Whether the chain ends where its head says it does."""
    head = AuditChainHead.objects.filter(chain=chain).first()
    if head is None:
        return ("chain has events but no head", None) if checked else None
    if head.last_sequence != last or not hashes_match(head.last_hash, last_hash):
        return (f"chain head expects the chain to end at event {head.last_sequence},"
                f" but it ends at {last}: events are missing from the end",
                head.last_sequence)
    return None


def _key_problem(last_key, current, last):
    """Whether the chain ends on the current key (T15): until it does, a
    retired key could be used to add events to its end."""
    if last_key in (None, current):
        return None
    return (f"chain ends on key {last_key!r}, not the current key {current!r}:"
            " run `manage.py audit_rotate_key`", last)
