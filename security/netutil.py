"""Mijoz IP manzilini aniqlash. X-Forwarded-For FAQAT ishonchli proksi (TRUSTED_PROXIES) orqali kelgan bo'lsa hisobga olinadi,
aks holda sarlavhani istalgan mijoz soxtalashtirishi va tezlik cheklovi/auditni aldashi mumkin edi."""
import ipaddress
from functools import lru_cache


@lru_cache(maxsize=16)
def _networks(spec: str) -> tuple:
    out = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            out.append(ipaddress.ip_network(part, strict=False))
    return tuple(out)


def _in(ip: str, nets: tuple) -> bool:
    try:
        a = ipaddress.ip_address(ip.strip())
    except ValueError:
        return False
    return any(a in n for n in nets)


def resolve_client_ip(peer: str | None, forwarded_for: str | None, trusted: str) -> str | None:
    nets = _networks(trusted or "")
    if not peer or not nets or not _in(peer, nets) or not forwarded_for:
        return peer
    # O'ngdan chapga: ishonchli proksilarni o'tkazib yuborib, birinchi ishonchsiz manzil haqiqiy mijoz
    for hop in reversed([h.strip() for h in forwarded_for.split(",") if h.strip()]):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer                      # buzilgan sarlavha: ishonmaymiz
        if not _in(hop, nets):
            return hop
    return peer
