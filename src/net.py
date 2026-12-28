"""HTTP oturumu, hata sınıflandırma ve geri çekilme yardımcıları (Tk yok)."""
import contextlib
import datetime
import email.utils
import queue
import threading
from typing import Any, Iterator

import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}

# Ana thread oturumu: test yamaları buraya düşer (sw._HTTP). Yan iş parçacıkları
# sınırlı (en fazla 4 oturum) sıcak LIFO havuzundan ödünç alıp iade eder; böylece
# TCP/TLS keep-alive korunur ve geçici thread'lerden oturum/soket sızıntısı olmaz.
_HTTP = requests.Session()
_HTTP.headers.update(HEADERS)
_HTTP_LOCK = threading.Lock()  # kullanılmıyor; eski import uyumluluğu

_POOL_MAX = 4
_SESSION_POOL: queue.LifoQueue[requests.Session] = queue.LifoQueue(maxsize=_POOL_MAX)
_POOL_SEM = threading.Semaphore(_POOL_MAX)


def _make_session() -> requests.Session:
    sess = requests.Session()
    sess.headers.update(HEADERS)
    return sess


@contextlib.contextmanager
def _borrow_session() -> Iterator[requests.Session]:
    """Ana thread'de _HTTP, yan thread'lerde sınırlı sıcak oturum havuzu."""
    if threading.current_thread() is threading.main_thread():
        yield _HTTP
        return
    _POOL_SEM.acquire()
    try:
        try:
            sess = _SESSION_POOL.get_nowait()
        except queue.Empty:
            sess = _make_session()
    except BaseException:
        _POOL_SEM.release()
        raise
    try:
        yield sess
    finally:
        try:
            _SESSION_POOL.put_nowait(sess)
        except queue.Full:
            sess.close()
        finally:
            _POOL_SEM.release()


def close_session_pool() -> None:
    """Havuzda boşta bekleyen oturumları kapatıp temizler."""
    while True:
        try:
            sess = _SESSION_POOL.get_nowait()
        except queue.Empty:
            break
        try:
            sess.close()
        except Exception:
            pass


_STATS_LOCK = threading.Lock()
# Süreç içi HTTP istek sayaçları; host başına. Kalıcı günlük toplamlar
# stock_widget tarafında api_stats.json'a yazılır.
HTTP_STATS: dict[str, int] = {}
HTTP_429_AT: float | None = None


def _host_key(url: str) -> str:
    """İstek sayaçları için host sınıfı."""
    text = (url or "").lower()
    if "yahoo" in text:
        return "yahoo"
    if "nasdaq" in text:
        return "nasdaq"
    if "github" in text:
        return "github"
    if "google" in text or "news" in text:
        return "news"
    return "other"


def _record_http(url: str, status: int | None) -> None:
    global HTTP_429_AT
    import time as _time
    with _STATS_LOCK:
        key = _host_key(url)
        HTTP_STATS[key] = HTTP_STATS.get(key, 0) + 1
        if status == 429:
            HTTP_429_AT = _time.time()


def http_stats_snapshot() -> tuple[dict[str, int], float | None]:
    """Sayaçların tutarlı bir kopyası (testler ve panel için)."""
    with _STATS_LOCK:
        return dict(HTTP_STATS), HTTP_429_AT


def _http_get(url: str, **kwargs: Any) -> requests.Response:
    try:
        with _borrow_session() as sess:
            response = sess.get(url, **kwargs)
    except Exception:
        _record_http(url, None)
        raise
    _record_http(url, getattr(response, "status_code", None))
    return response


def fetch_error_kind(exc: BaseException) -> str:
    """Ağ istisnasını kısa ve tutarlı bir hata türüne indirger."""
    if isinstance(exc, requests.exceptions.Timeout):
        return "timeout"
    if isinstance(exc, requests.exceptions.HTTPError):
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", 0)
        return "HTTP %s" % status if status else "HTTP"
    if isinstance(exc, requests.exceptions.ConnectionError):
        text = str(exc).lower()
        if any(marker in text for marker in (
                "name resolution", "getaddrinfo", "failed to resolve",
                "nodename nor servname",
                "temporary failure in name resolution")):
            return "DNS"
        return "bağlantı"
    return "diğer"


def fetch_error_summary(kinds: dict[str, int] | None) -> str:
    """Hata türü sayaçlarını tek satırlık özete çevirir."""
    kinds = kinds or {}
    order = {"DNS": 0, "timeout": 1, "bağlantı": 2, "HTTP 429": 3, "HTTP": 4}
    keys = sorted((key for key, count in (kinds or {}).items() if count),
                  key=lambda key: (order.get(key, 50), key))
    return ", ".join("%s %d" % (key, kinds[key]) for key in keys)

INTERVAL_OPEN = 15 * 60
INTERVAL_CLOSED = 60 * 60
INTERVAL_RETRY = 90
RETRY_BACKOFF_MAX = 15 * 60
THROTTLE_429 = 300


def retry_delay(streak: Any) -> int:
    """Üst üste başarısız tur için üstel geri çekilme (saniye)."""
    try:
        n = max(1, int(streak))
    except (TypeError, ValueError):
        n = 1
    return min(RETRY_BACKOFF_MAX, INTERVAL_RETRY * (2 ** (n - 1)))

def _retry_after(response: requests.Response | None,
                 default: int = THROTTLE_429) -> int:
    """429'daki Retry-After'ı saniyeye çevirir (sayı veya HTTP-date)."""
    if response is None:
        return default
    try:
        value = response.headers.get("Retry-After")
    except AttributeError:
        return default
    if not isinstance(value, (str, int, float)):
        return default
    text = str(value)
    try:
        return min(3600, max(60, int(float(text))))
    except (TypeError, ValueError):
        pass
    try:
        when = email.utils.parsedate_to_datetime(text)
        if when.tzinfo is None:
            when = when.replace(tzinfo=datetime.timezone.utc)
        seconds = (when - datetime.datetime.now(
            datetime.timezone.utc)).total_seconds()
        return min(3600, max(60, int(seconds)))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return default
