"""Makro şerit, ısı haritası şeridi ve kayan yazı (ticker) görünümü.

`StockWidget` sınıfına metot olarak bağlanır. Tema renklerini tipli `sw.THEME`
üzerinden okur; tüm test kancaları için yardımcı fonksiyonları `stock_widget`
modülünden çağırır.
"""
from __future__ import annotations
import ui_kit

import sys
import threading
import time
import tkinter as tk
from typing import Any

from sw_types import QuoteDict
import widget_features


def _swm() -> Any:
    return sys.modules["stock_widget"]


def _draw_macro_strip(self: Any, y: float) -> None:
    """Opsiyonel tek satırlık makro özet şeridi (SPY · QQQ · VIX · USD/TRY)."""
    sw = _swm()
    t = sw.THEME
    c = self.canvas
    c.delete("macro_strip")
    count = len(sw.MACRO_STRIP_SYMBOLS)
    if not count:
        return
    width = self.W - 2 * self.PAD
    slot_w = width / float(count)
    mid_y = y + self.s(9)
    quotes = getattr(self, "_macro_quotes", {}) or {}
    last = getattr(self, "last", {}) or {}
    for idx, (sym, label) in enumerate(sw.MACRO_STRIP_SYMBOLS):
        info = quotes.get(sym) or last.get(sym) or {}
        price = sw._to_float(info.get("price"))
        pct = sw._to_float(info.get("change_pct"))
        if sym in ("^VIX", "USDTRY=X"):
            val_txt = (
                (("%.1f" if sym == "^VIX" else "%.2f") % price)
                if price is not None
                else "—"
            )
        else:
            val_txt = ("%+.1f%%" % pct) if pct is not None else "—"
        col = (
            t.green
            if pct is not None and pct > 0
            else t.red
            if pct is not None and pct < 0
            else t.muted
        )
        cx = self.PAD + slot_w * (idx + 0.5)
        c.create_text(
            cx,
            mid_y,
            text="%s %s" % (label, val_txt),
            anchor="center",
            fill=col if val_txt != "—" else t.dim,
            font=ui_kit.ui_font(7, "bold"),
            tags=("macro_strip",),
        )


def _redraw_macro_strip(self: Any) -> None:
    if not self.cfg.get("macro_strip") or self.cfg.get("ticker_mode"):
        return
    my = getattr(self, "_macro_y", None)
    if my is not None:
        try:
            self._draw_macro_strip(my)
        except tk.TclError:
            pass


def _ensure_macro_quotes(self: Any, force: bool = False) -> None:
    """Makro şerit açıksa 5 dk TTL ile arka planda özet verileri çeker."""
    sw = _swm()
    if not self.cfg.get("macro_strip") or self._macro_busy or self.stop_flag.is_set():
        return
    now = time.time()
    if (
        not force
        and now - getattr(self, "_macro_ts", 0.0) < sw.MACRO_STRIP_TTL
        and self._macro_quotes
    ):
        return
    self._macro_busy = True

    def _worker() -> None:
        fetched: dict[str, QuoteDict] = {}
        try:
            for sym, _lbl in sw.MACRO_STRIP_SYMBOLS:
                if self.stop_flag.is_set():
                    break
                if sym in self.last and not force:
                    fetched[sym] = self.last[sym]
                    continue
                try:
                    fetched[sym] = sw.fetch_quote(sym, False)
                except Exception:
                    pass
        finally:
            def _apply() -> None:
                self._macro_busy = False
                if fetched:
                    self._macro_quotes.update(fetched)
                    self._macro_ts = time.time()
                    self._redraw_macro_strip()

            try:
                self.root.after(0, _apply)
            except (tk.TclError, RuntimeError):
                self._macro_busy = False

    threading.Thread(target=_worker, daemon=True).start()


def _draw_heatmap_strip(self: Any, y: float) -> None:
    """Değişim yüzdesine göre renklenen tıklanabilir mini sembol matrisi."""
    sw = _swm()
    t = sw.THEME
    c = self.canvas
    symbols = list(self._view_symbols or [])
    if not symbols:
        return
    cols = min(10, len(symbols))
    gap = self.s(3)
    width = self.W - 2 * self.PAD
    cell_w = max(self.s(18), (width - (cols - 1) * gap) / float(cols))
    cell_h = self.s(18)
    for idx, sym in enumerate(symbols):
        row, col = divmod(idx, 10)
        x1 = self.PAD + col * (cell_w + gap)
        y1 = y + row * self.s(21)
        x2 = min(self.W - self.PAD, x1 + cell_w)
        info = self.last.get(sym) or {}
        pct = sw._to_float(info.get("change_pct"))
        fill = widget_features.heat_color(pct, t.raised, t.green, t.red)
        tag = "heatcell_%d" % idx
        self._round_rect(
            x1, y1, x2, y1 + cell_h, self.s(4), fill=fill, tags=(tag, "heatmap_cell")
        )
        label = sym if len(sym) <= 5 else sym[:4] + "…"
        c.create_text(
            (x1 + x2) / 2.0,
            y1 + cell_h / 2.0,
            text=label,
            fill=t.fg,
            font=ui_kit.ui_font(6, "bold"),
            tags=(tag,),
        )

        def open_cell(_event: Any, symbol: str = sym) -> None:
            self.root.after(0, self.open_detail, symbol)

        c.tag_bind(tag, "<Button-1>", open_cell)


def toggle_ticker(self: Any) -> None:
    sw = _swm()
    self.cfg["ticker_mode"] = not bool(self.cfg.get("ticker_mode"))
    sw.save_config(self.cfg)
    self._ticker_gen = getattr(self, "_ticker_gen", 0) + 1
    self._render_keys.clear()
    self.build_ui()
    self._restore_position()


def _ticker_text_for(self: Any, sym: str) -> tuple[str, str]:
    """Tek sembollük kayan yazı parçası ve rengi."""
    sw = _swm()
    t = sw.THEME
    info = self.last.get(sym) or {}
    price = sw._to_float(info.get("price"))
    pct = sw._to_float(info.get("change_pct"))
    ext = (
        info.get("ext_session")
        if self.cfg.get("extended_hours", True)
        else None
    )
    if (
        ext
        and info.get("ext_price") is not None
        and info.get("ext_change_pct") is not None
    ):
        price = sw._to_float(info.get("ext_price"))
        pct = sw._to_float(info.get("ext_change_pct"))
    if price is None or pct is None:
        return "%s —" % sym, t.dim
    up = pct >= 0
    col = t.green if up else t.red
    if self.offline or getattr(self, "stale", False):
        col = t.muted
    arrow = "▲" if up else "▼"
    text = "%s %s %s%+.2f%%" % (
        sym,
        sw.fmt_money(price, info.get("currency")),
        arrow,
        pct,
    )
    if info.get("source") == "nasdaq":
        text = "NQ " + text
    return text, col


def _build_ticker_ui(self: Any) -> None:
    """Tek satır kayan yazı görünümü: liste/portföy/heatmap yerine."""
    sw = _swm()
    t = sw.THEME
    c = self.canvas
    W, H = self.W, self._ticker_height()
    self._pf_y = None
    if getattr(self, "_native_dwm", False):
        self.root.configure(bg=t.card)
        c.configure(bg=t.card)
        sw.update_borderless_dwm_border(self.root, border_color=t.divider)
        c.create_rectangle(0, 0, W, H, fill=t.card, outline="")
    else:
        r = self.s(12)
        if getattr(self, "_win10_rgn", False):
            self.root.configure(bg=t.card)
            c.configure(bg=t.card)
        self._round_rect(0, 0, W - 1, H - 1, r, fill=t.card, outline=t.divider)
        self._round_rect(
            1,
            1,
            W - 2,
            H - 2,
            max(2, r - 1),
            fill="",
            outline=sw.blend_color(t.fg, t.card, 0.90),
        )
        if getattr(self, "_win10_rgn", False):
            sw.apply_win10_round_region(self.root, W, H, r)
    mid = H / 2.0
    self._ticker_mid = mid
    self._ticker_clip = (self.s(14), W - self.s(46))
    self._ticker_gap = self.s(26)
    self.close_id = c.create_text(
        W - self.s(14),
        mid,
        text="✕",
        anchor="center",
        fill=t.dim,
        font=ui_kit.ui_font(8),
        tags=("close_btn",),
    )
    dot_x = W - self.s(34)
    dr = self.s(2.5)
    self.dot_id = c.create_oval(
        dot_x - dr,
        mid - dr,
        dot_x + dr,
        mid + dr,
        fill=t.muted,
        outline="",
        tags=("market_dot",),
    )
    self._build_ticker_items()
    band = self.s(11)
    clip_l, clip_r = self._ticker_clip
    c.create_rectangle(
        0, mid - band, clip_l, mid + band, fill=t.card, outline="", tags=("tick_mask",)
    )
    c.create_rectangle(
        clip_r, mid - band, W, mid + band, fill=t.card, outline="", tags=("tick_mask",)
    )
    c.tag_raise("tick_mask", "tick")
    c.tag_raise("close_btn")
    c.tag_raise("market_dot")
    self._ticker_start()


def _build_ticker_items(self: Any) -> None:
    """Kayan yazı zincirini kurar; kısa listeler görüntüyü dolduracak kadar tekrarlanır."""
    c = self.canvas
    c.delete("tick")
    self._ticker_items = []
    symbols = list(getattr(self, "_view_symbols", None) or [])
    if not symbols:
        return
    clip_l, clip_r = self._ticker_clip
    gap = self._ticker_gap
    viewport = clip_r - clip_l
    boost = 2 if self.cfg.get("accessibility_large") else 0
    font = ("Segoe UI", 9 + boost, "bold")
    x = float(clip_l)
    items = []
    for _ in range(8):
        batch = []
        for sym in symbols:
            text, col = self._ticker_text_for(sym)
            iid = c.create_text(
                x,
                self._ticker_mid,
                text=text,
                anchor="w",
                fill=col,
                font=font,
                tags=("tick", "ticksym_%s" % sym),
            )
            bb = c.bbox(iid)
            w = float(bb[2] - bb[0]) if bb else float(self.s(90))
            batch.append({"id": iid, "sym": sym, "x": x, "y": self._ticker_mid, "w": w})
            x += w + gap
        items.extend(batch)
        widest = max((it["w"] for it in batch), default=0.0)
        if x - clip_l >= viewport + gap + widest:
            break
    self._ticker_items = items
    c.tag_raise("tick_mask", "tick")
    c.tag_raise("close_btn")
    c.tag_raise("market_dot")


def _ticker_symbol_at(self: Any, x: float) -> str | None:
    for it in getattr(self, "_ticker_items", None) or []:
        if it["x"] <= x <= it["x"] + it["w"]:
            return it["sym"]
    return None


def _ticker_paused(self: Any) -> bool:
    if getattr(self, "_pointer_in_window", False):
        return True
    try:
        if self.root.state() == "withdrawn":
            return True
    except (tk.TclError, AttributeError):
        pass
    return False


def _ticker_advance(self: Any, dx: float | None = None) -> None:
    items = getattr(self, "_ticker_items", None)
    if not items:
        return
    step = dx if dx is not None else max(1, int(round(self.s(2))))
    clip_l, _clip_r = getattr(self, "_ticker_clip", (0, self.W))
    gap = getattr(self, "_ticker_gap", self.s(26))
    for it in items:
        it["x"] -= step
    if len(items) > 1:
        for it in items:
            if it["x"] + it["w"] < clip_l:
                right = max(o["x"] + o["w"] for o in items)
                it["x"] = right + gap
    for it in items:
        self.canvas.coords(it["id"], it["x"], it["y"])


def _ticker_start(self: Any) -> None:
    self._ticker_gen = getattr(self, "_ticker_gen", 0) + 1
    gen = self._ticker_gen
    root = getattr(self, "root", None)
    if root is None:
        return

    def step() -> None:
        if gen != getattr(self, "_ticker_gen", 0):
            return
        if not self.cfg.get("ticker_mode"):
            return
        try:
            if not self._ticker_paused():
                self._ticker_advance()
            self.root.after(40, step)
        except tk.TclError:
            pass

    try:
        root.after(40, step)
    except tk.TclError:
        pass
