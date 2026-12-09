"""Portföy ve alarm hesapları (saf, Tk/ağ yok)."""
import math
from typing import Any

from data_parse import _to_float
from formatting import fmt_money
from market_time import SESSION_LABEL

import widget_features
from chart_math import sma

JsonDict = dict[str, Any]

PORTFOLIO_CSV_HEADER = [
    "Sembol", "Adet", "Ortalama", "Hedef", "Not", "ParaBirimi",
    "Fiyat", "Deger", "Maliyet", "KarZarar", "GunlukDegisim",
]


def alarm_quote(info: JsonDict | None, extended: bool) -> tuple[float | None, float | None]:
    """Alarm için kullanılacak fiyat ve değişimi seçer.

    `extended` hem uygulamanın PÖ/PS ayarı hem alarmın kendi ayarı açıkken
    True olmalı. Dönüş: (fiyat, günlük_değişim_yüzdesi).
    """
    info = info or {}
    price = _to_float(info.get("price"))
    pct = _to_float((info or {}).get("change_pct"))
    if extended and (info or {}).get("ext_session") in SESSION_LABEL:
        ext_price = _to_float(info.get("ext_price"))
        if ext_price is not None:
            price = ext_price
            ext_pct = _to_float(info.get("ext_change_pct"))
            if ext_pct is not None:
                pct = ext_pct
    return price, pct

def display_price(info: JsonDict | None, extended: bool = True) -> float | None:
    """Kartla aynı fiyat: seans dışı veri varsa `ext_price`, yoksa `price`."""
    info = info or {}
    price = _to_float(info.get("price"))
    if extended and info.get("ext_session") in SESSION_LABEL:
        ext_price = _to_float(info.get("ext_price"))
        if ext_price is not None:
            return ext_price
    return price

def reference_close(info: JsonDict | None, extended: bool = True) -> float | None:
    """Günlük değişimin tabanı.

    Seans dışı gösterimde son normal kapanış (`price`), normal seansta
    önceki kapanış (`prev_close`). Yahoo PÖ penceresinde `chartPreviousClose`
    olarak bir önceki günü verebildiği için `prev_close` taban olamaz.
    """
    info = info or {}
    if (extended and info.get("ext_session") in SESSION_LABEL
            and _to_float(info.get("ext_price")) is not None):
        return _to_float(info.get("price"))
    return _to_float(info.get("prev_close"))

def previous_close_value(info: JsonDict | None, extended: bool = True) -> float | None:
    """'Önceki kapanış' etiketi: PÖ'de son normal kapanış, aksi hâlde prev_close."""
    info = info or {}
    if extended and info.get("ext_session") == "pre":
        return _to_float(info.get("price"))
    return _to_float(info.get("prev_close"))

def csv_safe_text(value: Any) -> str:
    """CSV/Excel hücresinde formül gibi çalıştırılabilecek metni nötrler."""
    text = str(value or "")
    if text.startswith(("=", "+", "-", "@", chr(9), chr(13))):
        return "'" + text
    return text

def portfolio_csv_rows(positions: dict[str, JsonDict] | None, last: dict[str, JsonDict] | None) -> list[list[Any]]:
    """Portföyü CSV satırlarına çevirir; para birimleri ayrı kalır."""
    positions = positions or {}
    rows = []
    for sym in sorted(positions):
        rec = positions[sym]
        if not isinstance(rec, dict):
            continue
        qty = _to_float(rec.get("qty")) or 0.0
        avg = _to_float(rec.get("avg")) or 0.0
        info = (last or {}).get(sym) or {}
        price = display_price(info)
        prev = reference_close(info)
        value = qty * price if price is not None else None
        cost = qty * avg
        pnl = value - cost if value is not None else None
        day = (qty * (price - prev)
               if price is not None and prev is not None else None)
        rows.append([
            csv_safe_text(sym), qty, avg,
            _to_float(rec.get("target")) or "",
            csv_safe_text(rec.get("note")),
            csv_safe_text(info.get("currency")),
            price if price is not None else "",
            round(value, 4) if value is not None else "",
            round(cost, 4),
            round(pnl, 4) if pnl is not None else "",
            round(day, 4) if day is not None else "",
        ])
    return rows

def is_quiet_time(now: Any, start: Any, end: Any) -> bool:
    """Sessiz saat aralığında mı? Gece yarısını aşan aralıkları destekler."""
    try:
        hour = int(now.hour)
        start = int(start) % 24
        end = int(end) % 24
    except (AttributeError, TypeError, ValueError):
        return False
    if start == end:
        return False
    if start < end:
        return start <= hour < end
    return hour >= start or hour < end

def evaluate_alarm(sym: str, info: JsonDict | None, rule: JsonDict, state: JsonDict, extended: bool = False, position: JsonDict | None = None) -> list[str]:
    """Alarmı değerlendirip state'i günceller; yeni olay metinlerini döndürür.

    State {sym: {"above": bool, "below": bool, "pct": bool,
    "profit": bool, "loss": bool}} biçimindedir. Koşul devam ettiği sürece
    bildirim tekrarlanmaz; koşul bozulunca alarm yeniden kurulur.
    `position` verilirse maliyete göre kâr/zarar eşikleri de denetlenir.
    """
    events: list[str] = []
    price, pct = alarm_quote(info, extended)
    if price is None:
        return events
    flags = state.setdefault(sym, {})
    cur = (info or {}).get("currency")
    checks = (
        ("above", price >= rule.get("above", math.inf),
         "%s %s üzerine çıktı (şimdi %s)"),
        ("below", price <= rule.get("below", -math.inf),
         "%s %s altına indi (şimdi %s)"),
    )
    for kind, active, template in checks:
        if kind not in rule:
            continue
        if active and not flags.get(kind):
            events.append(template % (sym, fmt_money(rule[kind], cur),
                                      fmt_money(price, cur)))
        flags[kind] = bool(active)
    if "pct" in rule and pct is not None:
        active = abs(pct) >= rule["pct"]
        if active and not flags.get("pct"):
            events.append("%s günlük değişim %+.2f%% (eşik ±%.2f%%)"
                          % (sym, pct, rule["pct"]))
        flags["pct"] = bool(active)
    avg = _to_float((position or {}).get("avg"))
    qty = _to_float((position or {}).get("qty"))
    if avg and avg > 0 and qty and qty > 0:
        pl_pct = (price / avg - 1.0) * 100.0
        for kind, active, label in (
                ("profit", pl_pct >= rule.get("profit", math.inf), "kâr"),
                ("loss", pl_pct <= -rule.get("loss", math.inf), "zarar")):
            if kind not in rule:
                continue
            if active and not flags.get(kind):
                events.append("%s maliyete göre %s %+.2f%% (eşik %.1f%%)"
                              % (sym, label, pl_pct, rule[kind]))
            flags[kind] = bool(active)

    # Hacim spike'ı: son bar ortalamanın `vol_spike` katı üstünde
    volumes = (info or {}).get("spark_volumes") or []
    if "vol_spike" in rule:
        ratio = widget_features.volume_spike(volumes)
        active = ratio is not None and ratio >= rule["vol_spike"]
        if active and ratio is not None and not flags.get("vol_spike"):
            events.append("%s hacim spike'ı %.1fx (eşik %.1fx)"
                          % (sym, ratio, rule["vol_spike"]))
        flags["vol_spike"] = bool(active)

    # RSI eşikleri: gün içi spark serisinden RSI14
    closes = [_to_float(v) for v in ((info or {}).get("spark") or [])]
    closes = [v for v in closes if v is not None]
    rsi_val = widget_features.rsi(closes)
    for kind, active, label in (
            ("rsi_above",
             rsi_val is not None and rsi_val >= rule.get("rsi_above", math.inf),
             "üstüne çıktı"),
            ("rsi_below",
             rsi_val is not None and rsi_val <= rule.get("rsi_below", -math.inf),
             "altına indi")):
        if kind not in rule or rsi_val is None:
            continue
        if active and not flags.get(kind):
            events.append("%s RSI %.0f %s (eşik %.0f)"
                          % (sym, rsi_val, label, rule[kind]))
        flags[kind] = bool(active)

    # SMA20 kesişimi: fiyat ortalamanın bir yanından diğerine geçince bir kez
    if rule.get("sma_cross") and len(closes) >= 21:
        line = sma(closes, 20)
        if line and len(line) >= 2 and line[-1] and line[-2]:
            # sma serisi closes ile aynı uzunlukta; son iki nokta yeterli
            tail = closes[-len(line):]
            diff_now = tail[-1] - line[-1]
            sign_now = 1 if diff_now >= 0 else -1
            stored = flags.get("sma_sign")
            if stored is not None and sign_now != stored:
                direction = "üzerine çıktı" if sign_now > 0 else "altına indi"
                events.append("%s SMA20 %s (fiyat %s, SMA %s)"
                              % (sym, direction,
                                 fmt_money(tail[-1], cur),
                                 fmt_money(line[-1], cur)))
            flags["sma_sign"] = sign_now
            flags["sma_cross"] = bool(stored is not None and sign_now != stored)
    return events


def portfolio_allocation(positions: Any, last: Any,
                         groups: Any = None,
                         extended: bool = False) -> JsonDict:
    """Portföy dağılımını para birimi bazında hesaplar (saf, ağ yok).

    Çıktı: {"by_currency": {cur: toplam}, "symbols": {cur: [(sym, değer, pct)]},
            "groups": {cur: [(grup, değer, pct)]}}. Yüzdeler kendi para
    birimi toplamı içinde normalize edilir; para birimleri arası toplama
    yapılmaz (kur verisi yok). Fiyatı olmayan pozisyonlar atlanır.
    """
    out: dict[str, Any] = {"by_currency": {}, "symbols": {}, "groups": {}}
    positions = positions if isinstance(positions, dict) else {}
    last = last if isinstance(last, dict) else {}
    groups = groups if isinstance(groups, dict) else {}
    for sym in sorted(positions):
        rec = positions.get(sym)
        if not isinstance(rec, dict):
            continue
        qty = _to_float(rec.get("qty"))
        info = last.get(sym) or {}
        price = display_price(info, extended)
        if qty is None or qty <= 0 or price is None:
            continue
        cur = info.get("currency") or "?"
        value = qty * price
        out["by_currency"][cur] = out["by_currency"].get(cur, 0.0) + value
        out["symbols"].setdefault(cur, []).append((sym, value))
        group = groups.get(sym) or "grupsuz"
        rows = out["groups"].setdefault(cur, {})
        rows[group] = rows.get(group, 0.0) + value
    for cur, total in out["by_currency"].items():
        rows = [(sym, val, val / total * 100.0 if total else 0.0)
                for sym, val in out["symbols"][cur]]
        rows.sort(key=lambda item: -item[1])
        out["symbols"][cur] = rows
        group_rows = [(name, val, val / total * 100.0 if total else 0.0)
                      for name, val in out["groups"][cur].items()]
        group_rows.sort(key=lambda item: -item[1])
        out["groups"][cur] = group_rows
    return out
