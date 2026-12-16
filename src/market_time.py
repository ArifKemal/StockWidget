"""NYSE seans takvimi ve veri yaşı yardımcıları (saf, Tk yok)."""
import datetime
import time
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from data_parse import _to_float

JsonDict = dict[str, Any]
ET_TZ = ZoneInfo("America/New_York")


def et_now() -> datetime.datetime:
    """America/New_York yerel saati (kamu API uyumu için naive döner)."""
    return datetime.datetime.now(datetime.timezone.utc).astimezone(ET_TZ).replace(tzinfo=None)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> datetime.date:
    """year/month ayındaki n. `weekday` (Pzt=0) gününü döndürür."""
    first = datetime.date(year, month, 1)
    return first + datetime.timedelta(
        days=(weekday - first.weekday()) % 7 + (n - 1) * 7)



def _last_weekday(year: int, month: int, weekday: int) -> datetime.date:
    """year/month ayındaki son `weekday` gününü döndürür."""
    if month == 12:
        last = datetime.date(year, 12, 31)
    else:
        last = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)
    return last - datetime.timedelta(days=(last.weekday() - weekday) % 7)


def _easter(year: int) -> datetime.date:
    """Gregoryen takvimde Paskalya pazarını döndürür (Good Friday için)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1
    return datetime.date(year, month, day)


def _observed(year: int, month: int, day: int) -> datetime.date:
    """Hafta sonuna denk gelen sabit tarihli tatili Cuma/Pazartesi'ye kaydırır."""
    d = datetime.date(year, month, day)
    if d.weekday() == 5:          # Cumartesi -> önceki Cuma
        return d - datetime.timedelta(days=1)
    if d.weekday() == 6:          # Pazar -> sonraki Pazartesi
        return d + datetime.timedelta(days=1)
    return d


@lru_cache(maxsize=32)
def _market_holidays_cached(year: int) -> frozenset[datetime.date]:
    days = [
        _observed(year, 1, 1),                       # Yılbaşı
        _nth_weekday(year, 1, 0, 3),                 # Martin Luther King (Ocak 3. Pzt)
        _nth_weekday(year, 2, 0, 3),                 # Presidents Day (Şubat 3. Pzt)
        _easter(year) - datetime.timedelta(days=2),  # Good Friday
        _last_weekday(year, 5, 0),                   # Memorial Day (Mayıs son Pzt)
        _observed(year, 6, 19) if year >= 2022       # Juneteenth (2022'den beri)
        else None,
        _observed(year, 7, 4),                       # Bağımsızlık Günü
        _nth_weekday(year, 9, 0, 1),                 # Labor Day (Eylül 1. Pzt)
        _nth_weekday(year, 11, 3, 4),                # Thanksgiving (Kasım 4. Per)
        _observed(year, 12, 25),                     # Noel
    ]
    return frozenset(d for d in days if d is not None)


def market_holidays(year: int) -> list[datetime.date]:
    """NYSE (ABD borsası) resmi tatillerini döndürür."""
    return sorted(_market_holidays_cached(year))


def is_market_holiday(day: datetime.date) -> bool:
    """Gün NYSE tatili mi?

    Yılbaşı Cumartesi'ye denk gelince gözlenen tatil bir önceki yılın
    31 Aralık'ına düşer; bu yüzden komşu yıl da kontrol edilir.
    """
    return day in market_holidays(day.year) or day in market_holidays(day.year + 1)


@lru_cache(maxsize=32)
def _early_closes_cached(year: int) -> frozenset[datetime.date]:
    holidays = set(_market_holidays_cached(year))
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    days = {thanksgiving + datetime.timedelta(days=1)}
    for month, day in ((7, 3), (12, 24)):
        d = datetime.date(year, month, day)
        if d.weekday() < 5 and d not in holidays:
            days.add(d)
    return frozenset(days)


def early_closes(year: int) -> set[datetime.date]:
    """NYSE erken kapanış (13:00 ET) günleri."""
    return set(_early_closes_cached(year))


def market_phase(et: datetime.datetime | None = None) -> str | None:
    """ABD borsası seansı: 'pre', 'regular', 'post' ya da None (kapalı)."""
    et = et or et_now()
    if et.weekday() >= 5:
        return None
    day = datetime.date(et.year, et.month, et.day)
    if is_market_holiday(day):
        return None
    t = et.hour * 60 + et.minute
    if 4 * 60 <= t < 9 * 60 + 30:          # 04:00–09:30 ET öncesi seans
        return "pre"
    early = day in _early_closes_cached(day.year)
    close = 13 * 60 if early else 16 * 60
    post_end = 17 * 60 if early else 20 * 60
    if 9 * 60 + 30 <= t < close:           # normal seans (erken kapanışta 13:00)
        return "regular"
    if close <= t < post_end:              # sonrası seans (erken kapanışta 17:00)
        return "post"
    return None


def market_open() -> bool:
    """Normal seans açık mı?"""
    return market_phase() == "regular"


def market_active() -> bool:
    """Herhangi bir seans (öncesi/normal/sonrası) açık mı?"""
    return market_phase() is not None


# Seans dışı etiketleri: piyasa öncesi / piyasa sonrası
SESSION_LABEL = {"pre": "PÖ", "post": "PS"}

# Bu yaştan eski veri "son güncelleme" sayılmaz; yaşı açıkça yazılır.
DATA_FRESH_SECONDS = 20 * 60


def _rel_seconds(seconds: float) -> str:
    """Saniyeyi kısa Türkçe yaş metnine çevirir (saf, test edilebilir)."""
    d = max(0, int(seconds))
    if d < 60:
        return "az önce"
    if d < 3600:
        return "%d dk önce" % (d // 60)
    if d < 86400:
        return "%d sa önce" % (d // 3600)
    return "%d gün önce" % (d // 86400)


def data_age_text(age: float | None, phase: str | None = None) -> str:
    """Durum metni: istek zamanı değil verinin yaşı (saf fonksiyon).

    Seans içinde taze veri "son güncelleme", eski veri "son veri" olarak
    yazılır. PÖ/PS penceresi açıkken bar yoksa bunun işlem olmadığı söylenir;
    böylece Cuma kapanışı pazartesi sabahı "az önce" gibi görünmez.
    """
    if age is None:
        return "güncelleniyor…"
    rel = _rel_seconds(age)
    if age >= DATA_FRESH_SECONDS:
        if phase in SESSION_LABEL:
            return "işlem yok · son veri %s" % rel
        return "son veri %s" % rel
    return "son güncelleme %s" % rel


def offline_status_text(last_success: float | None, now: float | None = None) -> str:
    """Çevrimdışıyken son başarılı güncellemeyi de gösterir."""
    if not last_success:
        return "çevrimdışı · deneniyor…"
    try:
        current = time.time() if now is None else float(now)
        age = max(0.0, current - float(last_success))
    except (TypeError, ValueError):
        return "çevrimdışı · deneniyor…"
    return "çevrimdışı · son başarılı %s" % _rel_seconds(age)


def bar_session(ts: float | None) -> str | None:
    """Bir 5 dk barının ET saatine göre seansı: 'pre', 'post' ya da None.

    Tatil/hafta sonu ayrımı yapılmaz: amaç barın hangi seansa ait olduğunu
    bilmek. Hafta sonu son bar Cuma 19:55 ise veri hâlâ seans sonrasıdır.
    Erken kapanış günlerinde normal seans 13:00'te, sonrası seans 17:00'de biter.
    """
    if ts is None:
        return None
    et = datetime.datetime.fromtimestamp(
        ts, datetime.timezone.utc).astimezone(ET_TZ).replace(tzinfo=None)
    t = et.hour * 60 + et.minute
    early = et.date() in _early_closes_cached(et.year)
    close = 13 * 60 if early else 16 * 60
    post_end = 17 * 60 + 5 if early else 20 * 60 + 5
    if 4 * 60 <= t < 9 * 60 + 30:
        return "pre"
    if close <= t < post_end:
        return "post"
    return None


def _et_offset_hours(day: datetime.date) -> int:
    """Verilen gün öğleninde ET'nin UTC farkı (-4 yaz, -5 kış)."""
    probe = datetime.datetime(day.year, day.month, day.day, 12, 0,
                              tzinfo=ET_TZ)
    offset = probe.utcoffset() or datetime.timedelta(hours=-5)
    return int(offset.total_seconds() // 3600)


def newest_quote_ts(quotes: dict[str, JsonDict] | None, fallback: float | None = None) -> float | None:
    """Sembol sözlüğündeki en yeni bar/quote zamanı.

    Durum satırı yaş hesabı ve açılışta snapshot yaşı için tek kaynak.
    """
    stamps = []
    for info in (quotes or {}).values():
        if not isinstance(info, dict):
            continue
        stamp = _to_float(info.get("bar_ts"))
        if stamp is None:
            stamp = _to_float(info.get("quote_ts"))
        if stamp:
            stamps.append(stamp)
    return max(stamps) if stamps else fallback


def us_quiet_hours(et: datetime.datetime | None = None) -> bool:
    """ABD'de yeni 5 dk barı beklenmeyen saatler.

    Hafta sonu/tatil ya da 20:05–04:00 ET: Yahoo chart'ta yeni veri olmaz.
    Erken kapanışta bu pencere 17:05'te başlar. Gece isteği duraklatma bu
    pencereyi kullanır; BIST/kripto açıkken `_fetch_cycle` bu kapıya hiç girmez.
    """
    et = et or et_now()
    if et.weekday() >= 5 or is_market_holiday(et.date()):
        return True
    minutes = et.hour * 60 + et.minute
    quiet_at = (17 * 60 + 5 if et.date() in early_closes(et.year)
                else 20 * 60 + 5)
    return minutes >= quiet_at or minutes < 4 * 60


def initial_stale(has_cache: bool, cfg: JsonDict, et: datetime.datetime | None = None) -> bool:
    """Açılışta önbellek bayrağı.

    Gece duraklatması açıkken canlı yanıt saatlerce beklenmeyeceği için
    önbellek etiketi/dimli satırlar yanıltıcı olur; yaş metni yeterli.
    """
    if not has_cache:
        return False
    if cfg.get("night_pause", True) and us_quiet_hours(et):
        return False
    return True


def trading_day(et: datetime.datetime | None = None) -> datetime.date:
    """1G grafiğin ait olduğu işlem günü (04:00 ET öncesi önceki güne düşer)."""
    et = et or et_now()
    day = et.date()
    if et.hour * 60 + et.minute < 4 * 60:
        day -= datetime.timedelta(days=1)
    for _ in range(14):
        if day.weekday() < 5 and not is_market_holiday(day):
            break
        day -= datetime.timedelta(days=1)
    return day


def session_epoch_range(et: datetime.datetime | None = None) -> tuple[int, int]:
    """Aktif/son işlem gününün 04:00–20:05 ET (erken kapanışta 17:05) aralığı."""
    et = et or et_now()
    day = trading_day(et)

    def epoch(hour, minute=0):
        wall = datetime.datetime(day.year, day.month, day.day, hour, minute,
                                 tzinfo=ET_TZ)
        return int(wall.timestamp())

    early = day in _early_closes_cached(day.year)
    end_hour, end_minute = (17, 5) if early else (20, 5)
    return epoch(4), epoch(end_hour, end_minute)
