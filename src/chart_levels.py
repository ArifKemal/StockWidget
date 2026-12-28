"""Grafik fiyat seviyeleri / notları doğrulama ve yatay çizgi hit-test (Tk yok)."""
from __future__ import annotations

import math
import re
from typing import Any, Sequence
import uuid

from data_parse import _to_float

MAX_LEVELS_PER_SYMBOL = 8
MAX_LABEL_LEN = 24
DEFAULT_LEVEL_COLOR = "#e8b13f"

LEVEL_PRESETS: tuple[tuple[str, str], ...] = (
    ("Destek", "#3ddc84"),
    ("Direnç", "#ff5a5f"),
    ("Giriş", "#4c8dff"),
    ("Not", "#e8b13f"),
)

_SYMBOL_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-^=]{0,11}$")
_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_EXCHANGE_PREFIXES: dict[str, str] = {
    "NASDAQ": "",
    "NYSE": "",
    "AMEX": "",
    "ARCA": "",
    "NYSEARCA": "",
    "BATS": "",
    "CBOE": "",
    "OTC": "",
    "US": "",
    "BIST": ".IS",
    "IST": ".IS",
    "IMKB": ".IS",
}


def _clean_symbol(value: object) -> str | None:
    """Sembol adını config_store.clean_symbol ile uyumlu biçimde doğrular."""
    if not isinstance(value, str):
        return None
    sym = " ".join(value.split()).upper()
    prefix, sep, rest = sym.partition(":")
    if sep:
        if prefix not in _EXCHANGE_PREFIXES or not rest:
            return None
        suffix = _EXCHANGE_PREFIXES[prefix]
        sym = rest if (not suffix or rest.endswith(suffix)) else rest + suffix
    head, dot, tail = sym.rpartition(".")
    if dot and head and len(tail) == 1:
        sym = head + "-" + tail
    if not sym or not _SYMBOL_RE.match(sym):
        return None
    return sym


def clean_level_color(value: object, default: str = DEFAULT_LEVEL_COLOR) -> str:
    """#rrggbb rengini doğrular; geçersizse varsayılanı döndürür."""
    if isinstance(value, str):
        text = value.strip()
        if _HEX_COLOR_RE.match(text):
            return text.lower()
    return default


def clean_level_label(value: object) -> str:
    """Seviye etiketini temizler (kontrol karakteri yok, en fazla 24 karakter)."""
    if not isinstance(value, str):
        return ""
    cleaned = "".join(ch for ch in value if ord(ch) >= 32)
    return " ".join(cleaned.split())[:MAX_LABEL_LEN]


def _clean_level_id(value: object, seen: set[str]) -> str:
    if isinstance(value, str):
        cleaned = "".join(ch for ch in value.strip() if ord(ch) >= 32)[:32]
        if cleaned and cleaned not in seen:
            return cleaned
    idx = 1
    while f"lvl_{idx}" in seen:
        idx += 1
    return f"lvl_{idx}"


def make_level(
    price: float,
    label: str = "",
    color: str = DEFAULT_LEVEL_COLOR,
    level_id: str | None = None,
) -> dict[str, Any]:
    """Tek bir kalıcı fiyat seviyesi kaydı üretir."""
    num = _to_float(price)
    if num is None or num <= 0 or num > 1e12:
        raise ValueError("price must be a positive finite number")
    lid = (
        "".join(ch for ch in level_id.strip() if ord(ch) >= 32)[:32]
        if isinstance(level_id, str) and level_id.strip()
        else uuid.uuid4().hex[:8]
    )
    return {
        "id": lid or uuid.uuid4().hex[:8],
        "price": num,
        "label": clean_level_label(label),
        "color": clean_level_color(color),
    }


def clean_chart_levels(raw: object) -> dict[str, list[dict[str, Any]]]:
    """Sembol başına en fazla 8 kalıcı fiyat seviyesini doğrular.

    Kayıt biçimi: `{"AAPL": [{"id": "...", "price": 190.0, "label": "Destek", "color": "#3ddc84"}]}`.
    Geçersiz semboller, pozitif olmayan/sonlu olmayan fiyatlar ve bozuk satırlar sessizce atılır.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    if not isinstance(raw, dict):
        return out
    seen_per_sym: dict[str, set[str]] = {}
    for key, items in raw.items():
        sym = _clean_symbol(key)
        if not sym or not isinstance(items, (list, tuple)):
            continue
        bucket = out.setdefault(sym, [])
        seen = seen_per_sym.setdefault(sym, set())
        for rec in items:
            if len(bucket) >= MAX_LEVELS_PER_SYMBOL:
                break
            if not isinstance(rec, dict):
                continue
            price = _to_float(rec.get("price"))
            if price is None or price <= 0 or price > 1e12:
                continue
            lid = _clean_level_id(rec.get("id"), seen)
            seen.add(lid)
            bucket.append(
                {
                    "id": lid,
                    "price": price,
                    "label": clean_level_label(rec.get("label")),
                    "color": clean_level_color(rec.get("color")),
                }
            )
        if not bucket:
            out.pop(sym, None)
    return out


def hit_test_horizontal_lines(
    y_px: float,
    lines: Sequence[dict[str, Any]] | None,
    tol_px: float = 6.0,
) -> dict[str, Any] | None:
    """`tol_px` toleransı içinde `y_px`'e en yakın yatay alarm/seviye çizgisini döndürür."""
    y_val = _to_float(y_px)
    tol_val = _to_float(tol_px)
    if y_val is None or tol_val is None or tol_val < 0 or not lines:
        return None
    best: dict[str, Any] | None = None
    best_dist = tol_val + 1e-9
    for item in lines:
        if not isinstance(item, dict):
            continue
        ly = _to_float(item.get("y"))
        if ly is None:
            continue
        dist = abs(y_val - ly)
        if dist <= tol_val and dist < best_dist:
            best_dist = dist
            best = item
    return best


def y_to_clamped_price(
    y_px: float,
    y1: float,
    y2: float,
    lo: float,
    hi: float,
    log: bool = False,
) -> float | None:
    """Tuval Y koordinatını grafik sınırlarına sıkıştırılmış pozitif fiyata çevirir.

    Lineer ve log10 ölçekleri destekler; geçersiz sınır veya pozitif olmayan
    sonuçta `None` döndürür.
    """
    yf = _to_float(y_px)
    y1f = _to_float(y1)
    y2f = _to_float(y2)
    lof = _to_float(lo)
    hif = _to_float(hi)
    if yf is None or y1f is None or y2f is None or lof is None or hif is None:
        return None
    if y2f <= y1f or hif <= lof:
        return None
    cy = max(y1f, min(y2f, yf))
    ratio = (cy - y1f) / (y2f - y1f)
    if log:
        if lof <= 0 or hif <= 0:
            return None
        llo = math.log10(lof)
        lhi = math.log10(hif)
        val = 10.0 ** (lhi - ratio * (lhi - llo))
    else:
        val = hif - ratio * (hif - lof)
    if not math.isfinite(val) or val <= 0:
        return None
    return val
