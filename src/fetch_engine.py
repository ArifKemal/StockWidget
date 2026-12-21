"""Veri çekme döngüsü, kuyruk işleme, piyasa durumu ve alarm değerlendirme motoru.

`StockWidget` sınıfına metot olarak bağlanır. Test patch noktalarını korumak için
yardımcı fonksiyonları `stock_widget` modülünden dinamik olarak okur.
"""
from __future__ import annotations

import datetime
import math
import queue
import random
import sys
import time
import tkinter as tk
from typing import Any

import requests

from sw_types import QuoteDict


def _swm() -> Any:
    return sys.modules["stock_widget"]


def _check_alarms(self: Any) -> list[str]:
    """Yeni fiyatlarla eşikleri denetle; bildirimleri tek özette topla."""
    sw = _swm()
    events: list[str] = []
    for sym, rule in (self.cfg.get("alarms") or {}).items():
        info = self.last.get(sym)
        if not info:
            continue
        use_ext = self.cfg.get("extended_hours", True) and rule.get("extended", False)
        position = (self.cfg.get("positions") or {}).get(sym)
        events.extend(
            sw.evaluate_alarm(sym, info, rule, self._alarm_state, use_ext, position)
        )
    if events:
        self._notify_alarms(events)
    return events


def _notify_alarms(self: Any, events: Any) -> None:
    sw = _swm()
    for message in events:
        sw.log.warning("alarm: %s", message)
    text = events[0]
    if len(events) > 1:
        text += " (+%d alarm)" % (len(events) - 1)
    self.alarm_history = sw.append_alarm_history(self.alarm_history, events)
    sw.save_alarm_history(self.alarm_history)
    now = datetime.datetime.now()
    quiet = self.cfg.get("quiet_enabled") and sw.is_quiet_time(
        now, self.cfg.get("quiet_start", 23), self.cfg.get("quiet_end", 8)
    )
    muted = getattr(self, "_alarm_mute_until", 0) > time.time()
    if quiet or muted:
        sw.log.info("alarm bildirimi sessize alındı")
        return
    self._alarm_msg = text
    self._alarm_until = time.time() + 60
    self._update_status()
    if self.cfg.get("alarm_sound"):
        try:
            import winsound

            winsound.PlaySound(
                "SystemExclamation",
                winsound.SND_ALIAS | winsound.SND_ASYNC,
            )
        except Exception:
            sw.log.info("alarm sesi çalınamadı")
    icon = self.tray_icon
    if not icon:
        return
    try:
        icon.notify(text, "StockWidget alarmı")
    except Exception:
        sw.log.info("alarm tepsi bildirimi gösterilemedi")


def _record_history(self: Any) -> None:
    """Portföyün günlük toplamını (para birimi başına) yerelde sakla."""
    sw = _swm()
    totals = self._portfolio_by_currency()
    if not totals:
        return
    updated = sw.record_history(getattr(self, "history", []), totals)
    old = getattr(self, "history", [])
    if updated != old:
        self.history = updated
        sw.save_history(updated)


def poll_queue(self: Any) -> None:
    sw = _swm()
    try:
        try:
            while True:
                event = self.hotkey_queue.get_nowait()
                if event == "toggle":
                    self.toggle_visibility()
                elif event == "quit":
                    self.exit_app()
                    return
                elif event == "registered":
                    self._set_hotkey_hint(True)
                elif event == "unavailable":
                    self._set_hotkey_hint(False)
        except queue.Empty:
            pass
        try:
            results, offline = self.queue.get_nowait()
        except queue.Empty:
            results, offline = None, None
        if results is not None:
            self.apply_data(results, offline)
    except Exception:
        sw.log.exception("poll_queue hatası")
    finally:
        if not self.stop_flag.is_set():
            try:
                self.root.after(200, self.poll_queue)
            except tk.TclError:
                pass


def _phase_for(self: Any, sym: str) -> str | None:
    sw = _swm()
    info = self.last.get(sym) or {}
    profile = sw.exchange_profile(info, sym)
    if profile == "generic" and not info:
        profile = "us"
    if profile == "tr":
        return sw.tr_phase()
    if profile == "crypto":
        return sw.crypto_phase()
    if profile == "us":
        return sw.market_phase()
    return sw.market_state_phase(info.get("market_state"))


def _market_active(self: Any) -> bool:
    """Herhangi bir sembolün piyasası açık mı? (ABD/BIST/kripto)"""
    symbols = list(self.cfg.get("symbols") or [])
    if not symbols:
        return False
    return any(self._phase_for(sym) is not None for sym in symbols)


def _market_summary(self: Any) -> tuple[Any, ...]:
    """(herhangi faz, başlık etiketi, ayrıntı satırları) üretir."""
    sw = _swm()
    profiles = {}
    for sym in self._view_symbols or self.cfg.get("symbols") or []:
        info = self.last.get(sym) or {}
        profile = sw.exchange_profile(info, sym)
        if profile == "generic" and not info:
            profile = "us"
        if profile not in profiles:
            profiles[profile] = self._phase_for(sym)
    if not profiles:
        profiles = {"us": sw.market_phase()}
    phases = list(profiles.values())
    if "regular" in phases:
        any_phase: str | None = "regular"
    elif any(p in ("pre", "post") for p in phases):
        any_phase = "pre" if "pre" in phases else "post"
    else:
        any_phase = None
    details = [
        "%s: %s" % (sw.PROFILE_LABEL.get(profile, profile), sw.phase_label(phase, profile))
        for profile, phase in profiles.items()
    ]
    if len(profiles) == 1:
        profile, phase = next(iter(profiles.items()))
        label = sw.phase_label(phase, profile)
        if (
            profile == "us"
            and phase in ("pre", "post")
            and not self.cfg.get("extended_hours", True)
        ):
            label = ""
    else:
        label = "çoklu"
    return any_phase, label, details


def _auto_refresh_minutes(self: Any) -> int:
    """Sembol sayısına göre ölçeklenen açık-piyasa aralığı."""
    n = len(self.cfg.get("symbols") or []) or 1
    return min(45, max(15, math.ceil(2 * n / 5.0) * 5))


def _refresh_minutes(self: Any, is_open: Any) -> int:
    sw = _swm()
    if is_open:
        profile = self.cfg.get("refresh_profile", "normal")
        if profile == "sakin":
            return 30
        if profile == "aktif":
            return 5
        if profile == "auto":
            return self._auto_refresh_minutes()
    key = "refresh_open" if is_open else "refresh_closed"
    default = (sw.INTERVAL_OPEN if is_open else sw.INTERVAL_CLOSED) // 60
    try:
        return max(1, int(self.cfg.get(key, default)))
    except (TypeError, ValueError):
        return default


def fetch_loop(self: Any) -> None:
    """Veri döngüsü: tek bir hata döngüyü kalıcı olarak durdurmamalı."""
    sw = _swm()
    while not self.stop_flag.is_set():
        try:
            delay = self._fetch_cycle()
        except Exception:
            sw.log.exception("veri döngüsü hatası; yeniden denenecek")
            try:
                self.queue.put(({}, True))
            except Exception:
                pass
            self._fetch_fail_streak = getattr(self, "_fetch_fail_streak", 0) + 1
            delay = sw.retry_delay(self._fetch_fail_streak)
        self.wake.wait(delay)
        self.wake.clear()


def _fetch_cycle(self: Any) -> float:
    """Bir tur veri çeker ve bir sonraki turun gecikmesini döndürür."""
    sw = _swm()
    if not hasattr(self, "_fetch_fail_streak"):
        self._fetch_fail_streak = 0
    extended = self.cfg.get("extended_hours", True)
    is_open = self._market_active()
    night_stop = self.cfg.get("night_pause", True) and sw.us_quiet_hours()
    if (
        not is_open
        and not self._force_refresh
        and (self.cfg.get("pause_when_closed") or night_stop)
    ):
        return sw.PAUSE_POLL
    self._force_refresh = False
    symbols = list(self.cfg.get("symbols") or [])
    if not symbols:
        self.queue.put(({}, False))
        return self._refresh_minutes(False) * 60
    results, failures, attempted, backoff = self._fetch_symbols(symbols, extended)
    error_text = sw.fetch_error_summary(getattr(self, "_fetch_error_kinds", {}))
    if results:
        self._fetch_fail_streak = 0
        self._last_success_at = time.time()
        if error_text:
            sw.log.info("fetch: %d/%d başarılı (%s)", len(results), attempted, error_text)
        else:
            sw.log.info("fetch: %d/%d başarılı", len(results), attempted)
    elif attempted:
        self._fetch_fail_streak = getattr(self, "_fetch_fail_streak", 0) + 1
        suffix = " (%s)" % error_text if error_text else ""
        sw.log.warning(
            "fetch: %d/%d başarısız%s [üst üste %d]",
            failures,
            attempted,
            suffix,
            self._fetch_fail_streak,
        )
    if backoff:
        self.queue.put((results, not results))
        return backoff + random.uniform(3, min(30, backoff * 0.1))
    is_open = self._market_active()
    interval = self._refresh_minutes(is_open) * 60
    offline = bool(attempted) and not results
    if offline:
        interval = sw.retry_delay(self._fetch_fail_streak)
    self.queue.put((results, offline))
    return interval


def _fallback_quote(self: Any, sym: str, extended: bool) -> QuoteDict | None:
    """Yedek kaynak kapalıysa/başarısızsa None döner."""
    sw = _swm()
    if not getattr(self, "_fallback_enabled", False):
        return None
    try:
        return sw.fetch_fallback_quote(sym, extended)
    except Exception:
        return None


def _fetch_symbols(
    self: Any, symbols: Any, extended: bool
) -> tuple[dict[str, QuoteDict], int, int, float | None]:
    """Sembolleri sırayla çeker; 429 gelirse kalanları atlar."""
    sw = _swm()
    results: dict[str, QuoteDict] = {}
    failures = attempted = 0
    fallback_count = 0
    backoff = None
    kinds: dict[str, int] = {}
    self._fetch_error_kinds = kinds
    for i, sym in enumerate(symbols):
        if self.stop_flag.is_set():
            break
        if i and self.stop_flag.wait(0.4):
            break
        attempted += 1
        try:
            results[sym] = sw.fetch_quote(sym, extended)
        except requests.exceptions.HTTPError as exc:
            response = getattr(exc, "response", None)
            status = getattr(response, "status_code", 0)
            if status == 429:
                failures += 1
                kind = sw.fetch_error_kind(exc)
                kinds[kind] = kinds.get(kind, 0) + 1
                backoff = sw._retry_after(response)
                sw.log.warning("429: kalan semboller atlandı (%s sn)", backoff)
                break
            fallback = self._fallback_quote(sym, extended)
            if fallback:
                results[sym] = fallback
                fallback_count += 1
                sw.log.info("%s: Yahoo HTTP %s, Nasdaq yedeği", sym, status)
                continue
            failures += 1
            kind = sw.fetch_error_kind(exc)
            kinds[kind] = kinds.get(kind, 0) + 1
            sw.log.warning("%s: HTTP %s", sym, status)
        except Exception as exc:
            fallback = self._fallback_quote(sym, extended)
            if fallback:
                results[sym] = fallback
                fallback_count += 1
                sw.log.info("%s: Yahoo hatası, Nasdaq yedeği", sym)
                continue
            failures += 1
            kind = sw.fetch_error_kind(exc)
            kinds[kind] = kinds.get(kind, 0) + 1
            sw.log.warning("%s: %s", sym, exc)
    if fallback_count:
        sw.log.info("fetch: %d/%d Nasdaq yedeğinden", fallback_count, attempted)
    return results, failures, attempted, backoff
