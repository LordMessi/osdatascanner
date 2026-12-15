# Part of the OSdatascanner system, copyright © 2014-2026 Magenta ApS.
# This Source Code Form is subject to the terms of the Mozilla Public License,
# v. 2.0. If a copy of the MPL was not distributed with this file, you can
# obtain one at http://mozilla.org/MPL/2.0/.

"""The address a request came from, for the audit log (T10) and the sign-in limit (T29).

X-Forwarded-For can be set to anything by the client, so it's only used when the request came
from one of the reverse proxies listed in the setting AUDIT_TRUSTED_PROXIES; the address used
is then the last one in the header that isn't itself a trusted proxy."""

import ipaddress

from django.conf import settings


def client_ip(request) -> str:
    remote = request.META.get("REMOTE_ADDR", "")
    proxies = trusted_proxies()
    if not proxies or not _in(remote, proxies):
        return remote

    forwarded = [
            hop.strip()
            for hop in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
            if hop.strip()]
    for hop in reversed(forwarded):
        if not _in(hop, proxies):
            return hop
    return remote


def trusted_proxies():
    return [ipaddress.ip_network(net, strict=False)
            for net in getattr(settings, "AUDIT_TRUSTED_PROXIES", [])]


def _in(address, networks) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(ip in net for net in networks)
