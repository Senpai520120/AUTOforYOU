"""Which address counts as one visitor for the request limits.

An IPv6 client usually owns a whole /64 network and may take a new address for every request, so its network is the
visitor. nginx counts the same way (``$visitor`` in nginx/templates/default.conf.template).
"""
import ipaddress

from rest_framework.throttling import BaseThrottle

IPV6_VISITOR_PREFIX = 64

_full_address = BaseThrottle.get_ident


def visitor_address(address: str) -> str:
    """IPv4 as it is, IPv6 as its /64 network; whatever is not an address is returned unchanged."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 4:
        return address
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ipaddress.ip_network((int(ip), IPV6_VISITOR_PREFIX), strict=False))


def _visitor_ident(throttle, request):
    return visitor_address(_full_address(throttle, request))


def count_by_visitor_address() -> None:
    """Every limit asks ``get_ident``, those of DRF itself and the ones added later included.

    Replaced in the base class and not in subclasses: a view that takes a DRF throttle directly would silently
    count full addresses again.
    """
    BaseThrottle.get_ident = _visitor_ident
