# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""Who is acting right now, for code far away from the request or job that
started the work (like prepare_and_publish(), which every importer calls).

The background job runner sets this around each job, so the importers
themselves don't need to pass an actor along."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple, Optional
from uuid import UUID

from os2datascanner.projects.shared.client_address import client_ip

from .recorder import Actor


class Acting(NamedTuple):
    actor: Actor
    import_job: Optional[UUID] = None


_acting: ContextVar[Optional[Acting]] = ContextVar("audit_acting", default=None)


@contextmanager
def acting_as(actor: Actor, import_job: Optional[UUID] = None):
    """Makes the given actor (and import job) responsible for everything
    audited inside the with block."""
    token = _acting.set(Acting(actor, import_job))
    try:
        yield
    finally:
        _acting.reset(token)


def current(default: Actor) -> Acting:
    """Returns who is acting, or the given default actor if nobody has said."""
    return _acting.get() or Acting(default)


def actor_for_request(request) -> Actor:
    """Returns the logged-in user of a request as an audit actor, with their
    IP address.

    X-Forwarded-For can be set to anything by the client, so it's only used
    when the request came from one of the reverse proxies listed in the
    setting AUDIT_TRUSTED_PROXIES; the address recorded is then the last one
    in the header that isn't itself a trusted proxy."""
    return Actor.for_user(request.user, client_ip(request))


_audited_in_bulk: ContextVar[bool] = ContextVar("audit_in_bulk", default=False)


@contextmanager
def audited_in_bulk():
    """Marks the with block as auditing its own changes (like an import does
    in prepare_and_publish()), so the per-object signal handlers don't record
    them a second time."""
    token = _audited_in_bulk.set(True)
    try:
        yield
    finally:
        _audited_in_bulk.reset(token)


def is_audited_in_bulk() -> bool:
    return _audited_in_bulk.get()
