"""Başlık altı takip listesi ve grup hızlı sekme şeridi yardımcıları (Tk yok).

Tek listeli ve grupsuz kullanıcılarda sıfır görsel yük (`auto` modunda boş döner);
≥2 takip listesi veya ≥1 sembol grubu olduğunda tek tıkla ve `Ctrl+1..9` ile
geçiş yapılabilen kompakt sekme verisi ve genişlik sığdırma hesabı üretir.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

TAB_STRIP_MODES: tuple[str, ...] = ("auto", "watchlists", "groups", "off")


def normalize_tab_strip_mode(value: Any) -> str:
    """Geçersiz `tab_strip_mode` değerlerini `'auto'` varsayılanına düşürür."""
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in TAB_STRIP_MODES:
            return norm
    return "auto"


def _watchlist_tabs(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    raw_lists = cfg.get("watchlists")
    if not isinstance(raw_lists, dict):
        return []
    current = tuple(cfg.get("symbols") or [])
    tabs: list[dict[str, Any]] = []
    for name in sorted(k for k in raw_lists if isinstance(k, str) and k.strip()):
        syms = raw_lists.get(name)
        if not isinstance(syms, (list, tuple)) or not syms:
            continue
        tabs.append(
            {
                "id": name,
                "label": name,
                "kind": "watchlist",
                "active": tuple(syms) == current,
            }
        )
    return tabs


def _group_tabs(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    raw_groups = cfg.get("symbol_groups")
    if not isinstance(raw_groups, dict):
        return []
    symbols = cfg.get("symbols")
    sym_set = set(symbols) if isinstance(symbols, (list, tuple)) and symbols else None
    names = sorted(
        {
            g.strip()
            for sym, g in raw_groups.items()
            if isinstance(g, str)
            and g.strip()
            and (sym_set is None or sym in sym_set)
        }
    )
    if not names:
        return []
    active_raw = cfg.get("group_filter")
    active = active_raw if isinstance(active_raw, str) and active_raw in names else ""
    tabs: list[dict[str, Any]] = [
        {"id": "", "label": "Tümü", "kind": "group", "active": active == ""}
    ]
    for name in names:
        tabs.append(
            {
                "id": name,
                "label": name,
                "kind": "group",
                "active": active == name,
            }
        )
    return tabs


def resolve_tabs(cfg: dict[str, Any] | None) -> tuple[str, list[dict[str, Any]]]:
    """Konfigürasyondan etkin şerit modunu (`'watchlists'`, `'groups'` veya `''`) ve sekmeleri üretir.

    - `'off'`: her zaman `('', [])`
    - `'auto'`: ≥2 takip listesi varsa `'watchlists'`, değilse ≥1 grup varsa `'groups'`,
      aksi halde `('', [])` (tek listeli kullanıcılarda sıfır yük).
    - `'watchlists'`: ≥1 kayıtlı takip listesi varsa `'watchlists'`, yoksa `('', [])`.
    - `'groups'`: ≥1 grup varsa `'groups'`, yoksa `('', [])`.
    """
    if not isinstance(cfg, dict):
        return ("", [])
    mode = normalize_tab_strip_mode(cfg.get("tab_strip_mode"))
    if mode == "off":
        return ("", [])
    wl_tabs = _watchlist_tabs(cfg)
    grp_tabs = _group_tabs(cfg)
    if mode == "watchlists":
        return ("watchlists", wl_tabs) if wl_tabs else ("", [])
    if mode == "groups":
        return ("groups", grp_tabs) if grp_tabs else ("", [])
    # auto
    if len(wl_tabs) >= 2:
        return ("watchlists", wl_tabs)
    if grp_tabs:
        return ("groups", grp_tabs)
    return ("", [])


def fit_tabs(
    tabs: Sequence[dict[str, Any]],
    max_width: float,
    measure_fn: Callable[[str], float],
    pad_x: float = 7.0,
    gap: float = 4.0,
    overflow_w: float = 20.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Sekmeleri `max_width` içine sığdırır; taşanları `⋯` taşma menüsü için ayırır.

    Dönüş: `(visible_tabs, overflow_tabs)`.
    """
    items = list(tabs)
    if not items:
        return ([], [])
    if max_width <= 0:
        return ([], items)

    pad = max(0.0, float(pad_x))
    sp = max(0.0, float(gap))
    ov = max(0.0, float(overflow_w))
    widths = [max(0.0, float(measure_fn(str(tab.get("label") or "")))) + 2.0 * pad for tab in items]

    total = sum(widths) + sp * max(0, len(items) - 1)
    if total <= max_width:
        return (items, [])

    visible: list[dict[str, Any]] = []
    used = 0.0
    for tab, w in zip(items, widths):
        # Taşma hapı (`ov`) + ondan önceki boşluk (`sp`) her zaman ayrılır.
        if used + w + sp + ov <= max_width:
            visible.append(tab)
            used += w + sp
        else:
            break
    overflow = items[len(visible) :]
    return (visible, overflow)
