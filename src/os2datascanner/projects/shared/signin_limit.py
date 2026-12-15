# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""A limit on failed sign-ins with a password, per address (T29).

After SIGNIN_LIMIT_FAILURES failed sign-ins from one address within SIGNIN_LIMIT_WINDOW_SECONDS,
sign-ins from that address are refused for a minute, then twice as long after each further
failure, up to SIGNIN_LIMIT_MAX_BLOCK_SECONDS. While an address is refused, the password isn't
checked at all, so guessing gets nowhere and no further failures are audited.

Only addresses are limited, never usernames: a per-user lockout would let anyone lock an
administrator out.

The address must be the real client's. Behind a reverse proxy that isn't listed in
AUDIT_TRUSTED_PROXIES, every request seems to come from the proxy, and a limit would refuse
everybody at once. So private addresses are only limited once AUDIT_TRUSTED_PROXIES is set;
until then a warning is logged when a request carries X-Forwarded-For."""

import datetime
import ipaddress
import math

import structlog
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.dispatch import Signal
from django.utils import timezone
from prometheus_client import Counter

from .client_address import client_ip, trusted_proxies
from .models import FailedSignIns

logger = structlog.get_logger("signin_limit")

FIRST_BLOCK_SECONDS = 60

# Sent when an address is blocked, with the arguments request, address, failures, seconds.
# The admin module audits it.
signin_blocked = Signal()

BLOCKS = Counter(
    "os2datascanner_signin_blocked_total",
    "Times an address was blocked from signing in after too many failed sign-ins")

_warned_about_proxy = False


def _setting(name, default):
    return getattr(settings, name, default)


def limit_key(request):
    """The address to count failures for, or None if this request isn't limited."""
    if _setting("SIGNIN_LIMIT_FAILURES", 20) <= 0:
        return None
    try:
        ip = ipaddress.ip_address(client_ip(request))
    except ValueError:
        return None
    if not trusted_proxies() and not ip.is_global:
        _warn_about_proxy(request)
        return None
    exempt = [ipaddress.ip_network(net, strict=False)
              for net in _setting("SIGNIN_LIMIT_EXEMPT_NETWORKS", [])]
    if any(ip in net for net in exempt):
        return None
    if ip.version == 6:
        # One user usually has a whole /64 to choose addresses from
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def _warn_about_proxy(request):
    global _warned_about_proxy
    if not _warned_about_proxy and request.META.get("HTTP_X_FORWARDED_FOR"):
        _warned_about_proxy = True
        logger.warning(
            "sign-in limit not applied: the request came through a reverse proxy that isn't "
            "in AUDIT_TRUSTED_PROXIES, so the client's address isn't known",
            remote_addr=request.META.get("REMOTE_ADDR", ""))


def _window():
    return datetime.timedelta(seconds=_setting("SIGNIN_LIMIT_WINDOW_SECONDS", 900))


def blocked_seconds(key) -> int:
    """How many seconds sign-ins from the address are still refused for; 0 if they aren't."""
    blocked_until = (FailedSignIns.objects.filter(address=key)
                     .values_list("blocked_until", flat=True).first())
    if not blocked_until:
        return 0
    return max(0, math.ceil((blocked_until - timezone.now()).total_seconds()))


def register_failure(key, request) -> int:
    """Counts a failed sign-in. Returns how many seconds the address is now blocked for, or 0."""
    now = timezone.now()
    limit = _setting("SIGNIN_LIMIT_FAILURES", 20)
    with transaction.atomic():
        # Forget addresses that have been quiet for a whole window
        FailedSignIns.objects.filter(
            Q(blocked_until__isnull=True) | Q(blocked_until__lt=now),
            last_failure__lt=now - _window()).delete()
        row, _ = FailedSignIns.objects.select_for_update().get_or_create(
            address=key, defaults={"window_start": now, "last_failure": now})
        if row.failures < limit and row.window_start < now - _window():
            # Below the limit for a whole window: start counting again. An address that has
            # been blocked keeps its count until it has been quiet for a window, so that
            # each further failure doubles the block.
            row.failures, row.window_start = 0, now
        row.failures += 1
        row.last_failure = now
        seconds = 0
        if row.failures >= limit:
            over = min(row.failures - limit, 16)
            seconds = min(_setting("SIGNIN_LIMIT_MAX_BLOCK_SECONDS", 900),
                          FIRST_BLOCK_SECONDS * 2 ** over)
            row.blocked_until = now + datetime.timedelta(seconds=seconds)
        row.save()

        if seconds:
            # The alert: a warning in the log, a metric for monitoring, and an audit event in
            # the admin module. At most one per block, as nothing is counted while blocked.
            logger.warning("sign-ins from an address blocked after too many failures",
                           address=key, failures=row.failures, seconds=seconds)
            BLOCKS.inc()
            signin_blocked.send(sender=FailedSignIns, request=request, address=key,
                                failures=row.failures, seconds=seconds)
    return seconds
