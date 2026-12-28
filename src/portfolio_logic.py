"""Portföy ve alarm hesapları (saf, Tk/ağ yok)."""
import csv
import io
import math
from typing import Any

from config_store import clean_currency, clean_symbol
from data_parse import _to_float
from formatting import fmt_money
from fx_rates import clean_base_currency, convert_amount, get_fx_rate
from market_time import SESSION_LABEL

import widget_features
from chart_math import sma

JsonDict = dict[str, Any]

PORTFOLIO_CSV_HEADER = [
    "Sembol", "Adet", "Ortalama", "Hedef", "Not", "ParaBirimi",
    "Fiyat", "Deger", "Maliyet", "KarZarar", "GunlukDegisim",
]
PORTFOLIO_CSV_MAX_ROWS = 500
PORTFOLIO_CSV_MAX_BYTES = 1_000_000


def parse_csv_number(value: Any) -> float | None:
    """CSV sayısını çözümler; nokta ve virgül ondalığını destekler."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if text.startswith("'"):
        text = text[1:]
    if not text:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        if text.count(",") == 1:
            text = text.replace(",", ".")
        else:
            parts = text.split(",")
            if len(parts[0]) <= 3 and all(len(part) == 3 for part in parts[1:]):
                text = "".join(parts)
            else:
                return None
    elif text.count(".") > 1:
        parts = text.split(".")
        if len(parts[0]) <= 3 and all(len(part) == 3 for part in parts[1:]):
            text = "".join(parts)
        else:
            return None
    return _to_float(text)


def csv_import_text(value: Any) -> str:
    """Dışa aktarımdaki formül koruma apostrofunu geri alır."""
    text = str(value or "").strip()
    if (len(text) > 1 and text.startswith("'")
            and text[1] in ("=", "+", "-", "@", chr(9), chr(13))):
        return text[1:]
    return text


def parse_portfolio_csv_text(text: str) -> JsonDict:
    """Portföy CSV metnini doğrular.

    Dışa aktarım dosyasındaki fiyat/değer/k-z gibi hesaplanan kolonlar ve
    TOPLAM bölümü bilinçli olarak yok sayılır. Dönüş sözlüğünde geçerli
    `positions` ile kullanıcıya gösterilecek satır numaralı `errors` vardır;
    hatalı satırlar geçerli satırların içe aktarılmasını engellemez.
    """
    positions: dict[str, JsonDict] = {}
    errors: list[str] = []
    rows_seen = 0
    truncated = False
    reader = csv.reader(io.StringIO((text or "").lstrip("\ufeff")), delimiter=";")
    try:
        for line_no, row in enumerate(reader, 1):
            if rows_seen >= PORTFOLIO_CSV_MAX_ROWS:
                truncated = True
                break
            cells = [str(cell or "").strip() for cell in row]
            if not any(cells):
                continue
            rows_seen += 1
            first = cells[0]
            first_key = first.strip().lower()
            if first_key in ("sembol", "symbol"):
                continue
            if first_key in ("toplam", "total"):
                break
            if len(cells) < 3:
                errors.append("Satır %d: eksik sütun" % line_no)
                continue
            sym = clean_symbol(first)
            if not sym:
                errors.append("Satır %d: geçersiz sembol" % line_no)
                continue
            if sym in positions:
                errors.append("Satır %d: %s yineleniyor" % (line_no, sym))
                continue
            qty = parse_csv_number(cells[1])
            avg = parse_csv_number(cells[2])
            if qty is None or qty <= 0:
                errors.append("Satır %d: %s için geçersiz adet" % (line_no, sym))
                continue
            if avg is None or avg < 0:
                errors.append("Satır %d: %s için geçersiz ortalama" % (line_no, sym))
                continue
            if qty > 1e12 or avg > 1e12:
                errors.append("Satır %d: %s için sayı sınırı aşıldı" % (line_no, sym))
                continue
            rec: JsonDict = {"qty": qty, "avg": avg}
            target_text = cells[3] if len(cells) > 3 else ""
            if target_text:
                target = parse_csv_number(target_text)
                if target is None or target <= 0 or target > 1e12:
                    errors.append("Satır %d: %s için geçersiz hedef" % (line_no, sym))
                    continue
                rec["target"] = target
            note = csv_import_text(cells[4]) if len(cells) > 4 else ""
            note = " ".join(note.split())
            if note:
                rec["note"] = note[:120]
            if len(cells) > 5 and cells[5]:
                currency = clean_currency(cells[5])
                if not currency:
                    errors.append("Satır %d: %s için geçersiz para birimi" % (line_no, sym))
                    continue
                rec["currency"] = currency
            positions[sym] = rec
    except csv.Error as exc:
        errors.append("CSV okunamadı: %s" % exc)
    if truncated:
        errors.append("CSV çok uzun; ilk %d veri satırı okundu" % PORTFOLIO_CSV_MAX_ROWS)
    return {
        "positions": positions,
        "errors": errors,
        "rows": len(positions),
    }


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

def position_currency(rec: JsonDict | None, info: JsonDict | None,
                      default: str = "USD") -> str:
    """Pozisyonun para birimini seçer: explicit kayıt önce, sonra quote."""
    explicit = clean_currency((rec or {}).get("currency"))
    if explicit:
        return explicit
    quoted = clean_currency((info or {}).get("currency"))
    return quoted or default


def portfolio_extras_totals(cash: Any = None, dividends: Any = None,
                            realized: Any = None) -> dict[str, JsonDict]:
    """Nakit, temettü ve realize k/z defterlerini para birimi kovalarında toplar.

    Kur çevirisi yoktur; her para birimi ayrı kalır. `total` yalnızca bu üç
    bileşenin toplamıdır, açık pozisyonların piyasa değerini içermez.
    """
    out: dict[str, JsonDict] = {}

    def bucket(cur: str) -> JsonDict:
        return out.setdefault(cur, {"cash": 0.0, "dividends": 0.0,
                                    "realized": 0.0, "total": 0.0})

    if isinstance(cash, dict):
        for raw_cur, raw_amount in cash.items():
            cur = clean_currency(raw_cur)
            amount = _to_float(raw_amount)
            if cur and amount:
                bucket(cur)["cash"] += amount
    for entries, key in ((dividends, "dividends"), (realized, "realized")):
        if not isinstance(entries, list):
            continue
        for rec in entries:
            if not isinstance(rec, dict):
                continue
            cur = clean_currency(rec.get("currency"))
            amount = _to_float(rec.get("amount"))
            if cur and amount:
                bucket(cur)[key] += amount
    for rec in out.values():
        rec["total"] = rec["cash"] + rec["dividends"] + rec["realized"]
    return {cur: rec for cur, rec in out.items()
            if any(rec[key] for key in ("cash", "dividends", "realized"))}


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
            csv_safe_text(position_currency(rec, info)),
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


def unified_portfolio_totals(
    positions: Any,
    quotes: Any,
    base_currency: str,
    fx_rates: dict[str, float] | None,
    extended: bool = True,
) -> JsonDict | None:
    """Tüm açık pozisyonları tek bir baz para biriminde toplar.

    Dönüş: `{"currency", "value", "cost", "pnl", "pnl_pct", "day", "day_pct"}`.
    `base_currency` boşsa, fiyatlı pozisyon yoksa veya herhangi bir pozisyonun
    para birimi çevrilemiyorsa `None` döner; böylece çağıranlar güvenle ayrı
    para birimi kovalarına düşer.
    """
    target = clean_base_currency(base_currency)
    if not target:
        return None
    pos_map = positions if isinstance(positions, dict) else {}
    quote_map = quotes if isinstance(quotes, dict) else {}
    total_val = 0.0
    total_cost = 0.0
    total_day = 0.0
    have_price = False
    for sym, rec in pos_map.items():
        if not isinstance(rec, dict):
            continue
        qty = _to_float(rec.get("qty"))
        if qty is None or qty <= 0:
            continue
        info = quote_map.get(sym)
        if not isinstance(info, dict):
            continue
        price = display_price(info, extended)
        if price is None:
            continue
        avg = _to_float(rec.get("avg"))
        if avg is None or avg < 0:
            avg = 0.0
        cur = position_currency(rec, info)
        rate = get_fx_rate(cur, target, fx_rates)
        if rate is None:
            return None
        have_price = True
        val = qty * price * rate
        cost = qty * avg * rate
        total_val += val
        total_cost += cost
        ref = reference_close(info, extended)
        if ref is not None:
            total_day += qty * (price - ref) * rate
    if not have_price:
        return None
    pnl = total_val - total_cost
    pnl_pct = (pnl / total_cost * 100.0) if total_cost > 0 else None
    base = total_val - total_day
    day_pct = (total_day / base * 100.0) if base else 0.0
    return {
        "currency": target,
        "value": total_val,
        "cost": total_cost,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
        "day": total_day,
        "day_pct": day_pct,
    }


def portfolio_allocation(positions: Any, last: Any,
                         groups: Any = None,
                         extended: bool = False,
                         base_currency: str = "",
                         fx_rates: dict[str, float] | None = None) -> JsonDict:
    """Portföy dağılımını para birimi bazında hesaplar (saf, ağ yok).

    Çıktı: {"by_currency": {cur: toplam}, "symbols": {cur: [(sym, değer, pct)]},
            "groups": {cur: [(grup, değer, pct)]}}. `base_currency` verilirse ve
    kurlar `fx_rates` içinde mevcutsa tüm varlıklar ve gruplar tek `base_currency`
    kovasında birleştirilir; kur eksikse ilgili para birimi ayrı kovasında kalır.
    Fiyatı olmayan pozisyonlar atlanır.
    """
    out: dict[str, Any] = {"by_currency": {}, "symbols": {}, "groups": {}}
    positions = positions if isinstance(positions, dict) else {}
    last = last if isinstance(last, dict) else {}
    groups = groups if isinstance(groups, dict) else {}
    target_cur = clean_base_currency(base_currency)
    for sym in sorted(positions):
        rec = positions.get(sym)
        if not isinstance(rec, dict):
            continue
        qty = _to_float(rec.get("qty"))
        info = last.get(sym) or {}
        price = display_price(info, extended)
        if qty is None or qty <= 0 or price is None:
            continue
        cur = position_currency(rec, info, "?")
        value = qty * price
        if target_cur:
            converted = convert_amount(value, cur, target_cur, fx_rates)
            if converted is not None:
                cur = target_cur
                value = converted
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
