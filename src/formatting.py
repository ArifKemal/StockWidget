"""Para/hacim biçimlendirme yardımcıları (saf)."""
import math
from typing import Any


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def fmt_money(value: Any, currency: Any) -> str:
    number = _finite_float(value)
    if number is None:
        return "—"
    cur = currency if isinstance(currency, str) else ""
    prefix = {"USD": "$", "EUR": "€", "GBP": "£",
              "TRY": "₺"}.get(cur.upper())
    body = "{:,.2f}".format(number)
    if prefix:
        return prefix + body
    return body + (" " + cur if cur else "")


def fmt_volume(value: Any) -> str:
    number = _finite_float(value)
    if not number:
        return "—"
    if number >= 1e9:
        return "{:.2f}B".format(number / 1e9)
    if number >= 1e6:
        return "{:.1f}M".format(number / 1e6)
    if number >= 1e3:
        return "{:.0f}K".format(number / 1e3)
    return str(int(number))
