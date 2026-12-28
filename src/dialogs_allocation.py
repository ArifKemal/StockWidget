"""Portföy dağılım grafiği diyaloğu.

`dialogs.py`'den ayrıldı; ilk parametre StockWidget örneğidir ve ana sınıfa
metot olarak bağlanır. Renk/yardımcı erişimi çağrı anında ana modülden okunur.
"""

from __future__ import annotations
import ui_kit

import math
import sys
import tkinter as tk
from functools import partial
from typing import Any

from chart_math import squarified_treemap
from data_parse import _to_float
from formatting import fmt_money
from fx_rates import (
    clean_base_currency,
    default_fx_cache_path,
    fx_rate_badge,
    load_fx_cache,
    seed_rates_from_quotes,
)
from portfolio_logic import display_price, portfolio_allocation, position_currency

try:
    from PIL import Image, ImageDraw, ImageTk

    _PIL_OK = True
except Exception:
    _PIL_OK = False


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _hex_rgba(color: str, alpha: int = 255) -> tuple[int, int, int, int]:
    h = (color or "#4c8dff").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)
    except (ValueError, IndexError):
        return (76, 141, 255, alpha)


def _render_donut_photo(
    size: int,
    slices: list[tuple[str, float, str]],
    bg_hex: str,
    ring_hex: str,
    active_idx: int | None = None,
    master: Any = None,
) -> Any:
    """4x supersampled pürüzsüz PIL donut görüntüsü üretir (PIL yoksa None)."""
    if not _PIL_OK or size < 16 or not slices:
        return None
    ss = 4
    pad_px = 4 * ss
    dim = size * ss + pad_px * 2
    img = Image.new("RGBA", (dim, dim), _hex_rgba(bg_hex, 255))
    draw = ImageDraw.Draw(img)

    cx = dim / 2.0
    cy = dim / 2.0
    outer_r = (size * ss) / 2.0 - 2 * ss
    inner_r = outer_r * 0.62
    multi = len(slices) > 1
    gap_deg = 1.6 if multi else 0.0

    # PIL açıları: 0° = saat 3, saat yönünde artar → saat 12 için -90°
    angle = -90.0
    for idx, (_name, pct, col) in enumerate(slices):
        sweep = 360.0 * max(0.0, pct) / 100.0
        if sweep < 0.4:
            continue
        is_act = active_idx is not None and idx == active_idx
        r_out = outer_r + (3 * ss if is_act else 0)
        ox, oy = cx, cy
        if is_act and multi:
            mid_rad = math.radians(angle + sweep / 2.0)
            ox += math.cos(mid_rad) * (2.5 * ss)
            oy += math.sin(mid_rad) * (2.5 * ss)
        box = (ox - r_out, oy - r_out, ox + r_out, oy + r_out)
        fill = _hex_rgba(col, 255)
        if pct >= 99.95:
            draw.ellipse(box, fill=fill)
        else:
            a0 = angle + gap_deg / 2.0
            a1 = angle + sweep - gap_deg / 2.0
            if a1 <= a0:
                a0, a1 = angle, angle + sweep
            draw.pieslice(box, start=a0, end=a1, fill=fill)
        angle += sweep

    # İç delik + ince iç halka
    hole_box = (cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r)
    draw.ellipse(hole_box, fill=_hex_rgba(bg_hex, 255))
    ring_r = inner_r + 1 * ss
    draw.ellipse(
        (cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r),
        outline=_hex_rgba(ring_hex, 120),
        width=max(1, ss // 2),
    )

    out_dim = size + 8
    resample = getattr(Image, "Resampling", Image).LANCZOS
    resized = img.resize((out_dim, out_dim), resample)
    return ImageTk.PhotoImage(resized, master=master)


def open_portfolio_allocation(self) -> tk.Toplevel:
    """Portföy dağılım penceresi: pürüzsüz PIL donut veya yığılmış çubuk görünümü."""
    dlg = getattr(self, "_alloc_dlg", None)
    if dlg is not None and dlg.winfo_exists():
        dlg.deiconify()
        dlg.lift()
        dlg.focus_set()
        return dlg
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._alloc_dlg = dlg
    dlg.configure(bg=_swm().CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Portföy dağılımı")
    dlg.resizable(False, False)
    dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
    try:
        dlg.iconbitmap(_swm().ICON_FILE)
    except tk.TclError:
        pass
    _swm().dark_title_bar(dlg)
    dlg.bind("<Escape>", lambda ev: dlg.destroy())

    base_cur = clean_base_currency(self.cfg.get("portfolio_base_currency", ""))
    fx_rates: dict[str, float] = {}
    if base_cur:
        cached_fx, _cached_ts = load_fx_cache(default_fx_cache_path())
        fx_rates.update(cached_fx)
        fx_rates.update(
            seed_rates_from_quotes(self.last, getattr(self, "_macro_quotes", None))
        )
        app_rates = getattr(self, "_fx_rates", None)
        if isinstance(app_rates, dict):
            fx_rates.update(app_rates)

    positions_cfg = self.cfg.get("positions") or {}
    extended_hours = bool(self.cfg.get("extended_hours", True))
    orig_currencies: list[str] = []
    if isinstance(positions_cfg, dict):
        for sym, rec in positions_cfg.items():
            if not isinstance(rec, dict):
                continue
            qty = _to_float(rec.get("qty"))
            info = (self.last or {}).get(sym) or {}
            if qty and qty > 0 and display_price(info, extended_hours) is not None:
                c = position_currency(rec, info, "?")
                if c not in orig_currencies:
                    orig_currencies.append(c)

    data = portfolio_allocation(
        positions_cfg,
        self.last,
        self.cfg.get("symbol_groups"),
        extended_hours,
        base_currency=base_cur,
        fx_rates=fx_rates if base_cur else None,
    )
    pad = s(14)
    row_h = s(22)
    width = s(470)
    hidden = bool(self.cfg.get("hide_portfolio_amount"))
    mono = getattr(self, "mono", "Consolas")
    currencies = sorted(data["by_currency"], key=lambda c: -data["by_currency"][c])
    unified_badge = (
        fx_rate_badge(orig_currencies, base_cur, fx_rates)
        if base_cur and currencies == [base_cur] and len(orig_currencies) >= 1
        else ""
    )

    # başlık + görünüm & palet seçimi
    header = _swm().dialog_header(
        dlg,
        "Portföy dağılımı",
        pad=pad,
        subtitle="Para birimleri ayrı normalize edilir; dilim veya satır üzerine gelerek incele.",
    )
    init_tm_mode = self.cfg.get("treemap_color_mode", "daily")
    if init_tm_mode not in ("daily", "pl"):
        init_tm_mode = "daily"
    vars_ref: dict[str, tk.StringVar] = {
        "mode": tk.StringVar(value=self.cfg.get("alloc_chart", "bar")),
        "pal": tk.StringVar(value=self.cfg.get("alloc_palette", "categorical")),
        "tm_color": tk.StringVar(value=init_tm_mode),
    }

    def _var_get(key: str, default: str = "") -> str:
        var = vars_ref.get(key)
        return var.get() if var is not None else default

    def _var_set(key: str, value: str) -> None:
        var = vars_ref.get(key)
        if var is not None:
            var.set(value)

    canvas = tk.Canvas(dlg, width=width, bg=_swm().CARD, highlightthickness=0, bd=0)
    canvas.pack()

    seg_btns: dict[str, tk.Button] = {}
    photos: list[Any] = []
    donut_cache: dict[tuple[Any, ...], Any] = {}
    pie_state: dict[str, dict[str, Any]] = {}
    # Hover bölgeleri: donut merkezleri, lejant satırları ve çubuk satırları
    pie_hits: list[dict[str, Any]] = []
    row_hits: list[dict[str, Any]] = []
    active_by_cur: dict[str, int | None] = {}
    cursor_state: dict[str, str] = {"shape": ""}

    def _on_destroy(ev: tk.Event) -> None:
        if ev.widget is not dlg:
            return
        donut_cache.clear()
        photos.clear()
        pie_state.clear()
        vars_ref.clear()
        self._alloc_dlg = None

    dlg.bind("<Destroy>", _on_destroy)

    def paint_seg() -> None:
        cur_mode = _var_get("mode", "bar")
        cur_pal = _var_get("pal", "categorical")
        cur_tm = _var_get("tm_color", "daily")
        for m, b in seg_btns.items():
            active = cur_mode == m
            b.configure(
                bg=_swm().ACCENT if active else _swm().BTN,
                fg="#ffffff" if active else _swm().FG,
                activebackground=_swm().ACCENT_HOVER if active else _swm().BTN_HOVER,
            )
        is_treemap = cur_mode == "treemap"
        if is_treemap:
            pal_btn.pack_forget()
            if not tm_color_btn.winfo_manager():
                tm_color_btn.pack(side="left")
            tm_color_btn.configure(
                text="K/Z %" if cur_tm == "pl" else "Günlük %",
                bg=_swm().BTN if cur_tm == "pl" else _swm().RAISED,
                fg=_swm().ACCENT if cur_tm == "pl" else _swm().MUTED,
            )
        else:
            tm_color_btn.pack_forget()
            if not pal_btn.winfo_manager():
                pal_btn.pack(side="left")
            pal_btn.configure(
                text="Sembol" if cur_pal == "symbol" else "Palet",
                state="normal",
                cursor="hand2",
                bg=_swm().RAISED if cur_pal == "categorical" else _swm().BTN,
                fg=_swm().ACCENT if cur_pal == "symbol" else _swm().MUTED,
            )

    def pick(mode: str) -> None:
        if mode not in ("bar", "pie", "treemap"):
            return
        _var_set("mode", mode)
        self.cfg["alloc_chart"] = mode
        _swm().save_config(self.cfg)
        active_by_cur.clear()
        donut_cache.clear()
        paint_seg()
        draw()

    def toggle_palette() -> None:
        nxt = "symbol" if _var_get("pal", "categorical") == "categorical" else "categorical"
        _var_set("pal", nxt)
        self.cfg["alloc_palette"] = nxt
        _swm().save_config(self.cfg)
        donut_cache.clear()
        rebuild_colors()
        paint_seg()
        draw()

    def toggle_tm_color() -> None:
        nxt = "pl" if _var_get("tm_color", "daily") == "daily" else "daily"
        _var_set("tm_color", nxt)
        self.cfg["treemap_color_mode"] = nxt
        _swm().save_config(self.cfg)
        paint_seg()
        draw()

    for label, mode in (("Treemap", "treemap"), ("Pasta", "pie"), ("Çubuk", "bar")):
        b = _swm().modern_button(
            header,
            text=label,
            bd=0,
            cursor="hand2",
            font=ui_kit.ui_font(8, "bold"),
            padx=s(10),
            pady=s(2),
            command=partial(pick, mode),
        )
        b.pack(side="right", padx=(s(4), 0))
        seg_btns[mode] = b

    opt_slot = tk.Frame(header, bg=_swm().CARD)
    opt_slot.pack(side="right", padx=(0, s(6)))

    pal_btn = _swm().modern_button(
        opt_slot,
        text="Palet",
        bd=0,
        cursor="hand2",
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=toggle_palette,
    )
    tm_color_btn = _swm().modern_button(
        opt_slot,
        text="Günlük %",
        bd=0,
        cursor="hand2",
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=toggle_tm_color,
    )

    color_map: dict[str, str] = {}

    def rebuild_colors() -> None:
        color_map.clear()
        sym_colors = self.cfg.get("symbol_colors") or {}
        use_sym = _var_get("pal", "categorical") == "symbol"
        for cur in currencies:
            rows = data["symbols"][cur]
            for idx, (name, _value, _pct) in enumerate(rows):
                custom = sym_colors.get(name) if use_sym else None
                color_map[name] = (
                    custom
                    if isinstance(custom, str) and custom.startswith("#")
                    else _swm().CHART_PALETTE[idx % len(_swm().CHART_PALETTE)]
                )
            gstart = len(rows)
            for idx, (name, _value, _pct) in enumerate(data["groups"][cur]):
                color_map["G:" + name] = _swm().CHART_PALETTE[
                    (gstart + idx) % len(_swm().CHART_PALETTE)
                ]

    def color_for(name: str) -> str:
        return str(
            color_map.get(name) or color_map.get("G:" + name) or _swm().ACCENT
        )

    rebuild_colors()
    inner_w = width - pad * 2

    def pie_height(rows: Any) -> int:
        size = s(134)
        legend_h = len(rows) * s(24) + s(10)
        return max(size + s(16), legend_h)

    def treemap_height() -> int:
        return s(192)

    def _treemap_metric(sym: str) -> float | None:
        info = (self.last or {}).get(sym) or {}
        if _var_get("tm_color", "daily") == "pl":
            pos = positions_cfg.get(sym) if isinstance(positions_cfg, dict) else None
            avg = _to_float((pos or {}).get("avg"))
            price = display_price(info, extended_hours)
            if avg is not None and avg > 0 and price is not None:
                return (float(price) / float(avg) - 1.0) * 100.0
            return None
        chg = info.get("change_pct")
        if isinstance(chg, (int, float)) and not isinstance(chg, bool):
            return float(chg)
        return None

    def draw_treemap(rows: Any, cur: str, y0: float) -> None:
        """Finviz tarzı squarified treemap: alan = ağırlık, renk = günlük % veya K/Z %."""
        x1 = pad + s(12)
        w = inner_w - s(24)
        h = s(164)
        y1 = y0 + s(4)
        gap = max(1, s(2))
        act_idx = active_by_cur.get(cur)
        tm_mode = _var_get("tm_color", "daily")
        scale = 20.0 if tm_mode == "pl" else 4.0
        rects = squarified_treemap([val for _n, val, _p in rows], x1, y1, w, h)
        for idx, rx1, ry1, rx2, ry2 in rects:
            sym, val, pct = rows[idx]
            tx1, ty1 = rx1 + gap, ry1 + gap
            tx2, ty2 = rx2 - gap, ry2 - gap
            if tx2 - tx1 < 4 or ty2 - ty1 < 4:
                continue
            is_act = act_idx is not None and act_idx == idx
            metric = _treemap_metric(sym)
            if metric is not None:
                mag = min(1.0, abs(metric) / scale)
                base_col = _swm().GREEN if metric >= 0 else _swm().RED
                strength = (0.34 + 0.44 * mag) if is_act else (0.20 + 0.36 * mag)
                fill = _swm().blend_color(_swm().CARD, base_col, strength)
                outline = base_col if is_act else _swm().blend_color(_swm().CARD, base_col, 0.55)
            else:
                fill = _swm().BTN_HOVER if is_act else _swm().BTN
                outline = _swm().ACCENT if is_act else _swm().DIVIDER
            _swm().round_rect(
                canvas, tx1, ty1, tx2, ty2, s(5), fill=fill, outline=outline
            )
            row_hits.append(
                {"cur": cur, "idx": idx, "x1": tx1, "y1": ty1, "x2": tx2, "y2": ty2}
            )
            tw = tx2 - tx1
            th = ty2 - ty1
            cx = (tx1 + tx2) / 2.0
            cy = (ty1 + ty2) / 2.0
            fg_col = ui_kit.contrast_fg(fill)
            if tw >= s(72) and th >= s(50):
                canvas.create_text(
                    cx, cy - s(10), text=sym, fill=fg_col, font=ui_kit.ui_font(9, "bold")
                )
                sub = "%.1f%%" % pct
                if metric is not None:
                    sub += " · %+.1f%%" % metric
                canvas.create_text(
                    cx, cy + s(4), text=sub, fill=fg_col, font=(mono, 7, "bold")
                )
                if not hidden and th >= s(64):
                    canvas.create_text(
                        cx, cy + s(16), text=fmt_money(val, cur), fill=fg_col, font=(mono, 7)
                    )
            elif tw >= s(40) and th >= s(26):
                canvas.create_text(
                    cx, cy - s(5), text=sym, fill=fg_col, font=ui_kit.ui_font(8, "bold")
                )
                canvas.create_text(
                    cx, cy + s(6), text="%.0f%%" % pct, fill=fg_col, font=(mono, 7)
                )
            elif tw >= s(22) and th >= s(14):
                canvas.create_text(
                    cx, cy, text=sym[:4], fill=fg_col, font=ui_kit.ui_font(6, "bold")
                )

        # Alt özet şeridi (hover edilen kutu bilgisi)
        foot_y = y1 + h + s(14)
        if act_idx is not None and 0 <= act_idx < len(rows):
            sym, val, pct = rows[act_idx]
            metric = _treemap_metric(sym)
            val_s = "•••" if hidden else fmt_money(val, cur)
            chg_s = (" · %+.2f%%" % metric) if metric is not None else ""
            txt = "%s · %.1f%% · %s%s" % (sym, pct, val_s, chg_s)
            col = _swm().FG
        else:
            txt = (
                "Alan: ağırlık · Renk: K/Z %"
                if tm_mode == "pl"
                else "Alan: ağırlık · Renk: günlük değişim %"
            )
            col = _swm().DIM
        canvas.create_text(
            x1, foot_y, text=txt, anchor="w", fill=col, font=ui_kit.ui_font(7)
        )

    def draw_stacked_strip(rows: Any, y0: float) -> float:
        """Kart üstünde tüm dağılımı tek bakışta gösteren yığılmış özet şeridi."""
        x1 = pad + s(12)
        x2 = pad + inner_w - s(12)
        total_w = x2 - x1
        h = s(7)
        _swm().round_rect(canvas, x1, y0, x2, y0 + h, s(3), fill=_swm().TRACK)
        cur_x = x1
        for idx, (name, _value, pct) in enumerate(rows):
            seg_w = total_w * pct / 100.0
            if seg_w < 1.5:
                continue
            nxt_x = min(x2, cur_x + seg_w)
            gap = 1.5 if idx < len(rows) - 1 and (nxt_x - cur_x) > 4 else 0.0
            canvas.create_rectangle(
                cur_x,
                y0,
                max(cur_x + 1, nxt_x - gap),
                y0 + h,
                fill=color_for(name),
                outline="",
            )
            cur_x = nxt_x
        return y0 + h + s(10)

    def draw_bars(rows: Any, cur: str, y0: float, group: bool = False) -> float:
        bar_w = s(168)
        label_w = s(82)
        inset = pad + s(12)
        rh = row_h + s(3)
        act = None if group else active_by_cur.get(cur)
        for idx, (name, value, pct) in enumerate(rows):
            is_act = act is not None and act == idx
            if is_act:
                _swm().round_rect(
                    canvas,
                    pad + s(6),
                    y0,
                    pad + inner_w - s(6),
                    y0 + rh - s(1),
                    s(6),
                    fill=_swm().HOVER,
                )
            cy = y0 + rh / 2.0
            short = name if len(name) <= 10 else name[:9] + "…"
            col = color_for("G:" + name if group else name)
            # renk noktası + sembol
            canvas.create_oval(
                inset,
                cy - s(3),
                inset + s(6),
                cy + s(3),
                fill=col,
                outline="",
            )
            canvas.create_text(
                inset + s(11),
                cy,
                text=short,
                anchor="w",
                fill=_swm().FG,
                font=(mono, 8, "bold"),
            )
            bx = inset + label_w
            bar_h = s(9) if is_act else s(7)
            by1 = cy - bar_h / 2.0
            by2 = cy + bar_h / 2.0
            _swm().round_rect(
                canvas, bx, by1, bx + bar_w, by2, s(4), fill=_swm().TRACK
            )
            fill_w = max(s(3), bar_w * pct / 100.0) if pct > 0 else 0
            if fill_w:
                _swm().round_rect(
                    canvas, bx, by1, bx + fill_w, by2, s(4), fill=col
                )
            canvas.create_text(
                pad + inner_w - s(12),
                cy,
                text="%.1f%%" % pct,
                anchor="e",
                fill=_swm().ACCENT if is_act else _swm().FG,
                font=(mono, 8, "bold"),
            )
            if not hidden:
                canvas.create_text(
                    bx + bar_w + s(10),
                    cy,
                    text=fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().MUTED if is_act else _swm().DIM,
                    font=(mono, 7),
                )
            if not group:
                row_hits.append(
                    {
                        "cur": cur,
                        "idx": idx,
                        "x1": pad + s(6),
                        "y1": y0,
                        "x2": pad + inner_w - s(6),
                        "y2": y0 + rh,
                    }
                )
            y0 += rh
        return y0

    def _get_donut_photo(
        cur: str, active_idx: int | None, rows: Any, size: int
    ) -> Any:
        pal_mode = _var_get("pal", "categorical")
        key = (cur, active_idx, size, pal_mode, base_cur)
        if key in donut_cache:
            return donut_cache[key]
        slices = [(name, pct, color_for(name)) for name, _val, pct in rows]
        photo = _render_donut_photo(
            size,
            slices,
            _swm().RAISED,
            _swm().DIVIDER,
            active_idx=active_idx,
            master=self.root,
        )
        if photo is not None:
            donut_cache[key] = photo
        return photo

    def _update_pie_hover(cur: str) -> bool:
        st = pie_state.get(cur)
        if not st or st.get("img_id") is None:
            return False
        rows = st["rows"]
        act = active_by_cur.get(cur)
        photo = _get_donut_photo(cur, act, rows, st["size"])
        if photo is None:
            return False
        if photo not in photos:
            photos.append(photo)
        canvas.itemconfig(st["img_id"], image=photo)

        # Merkez metni güncelle
        focus_idx = act if (act is not None and 0 <= act < len(rows)) else 0
        if rows:
            fname, fval, fpct = rows[focus_idx]
            fshort = fname if len(fname) <= 8 else fname[:7] + "…"
            if st["lbl_id"] is not None:
                canvas.itemconfig(
                    st["lbl_id"],
                    text=fshort,
                    fill=color_for(fname) if act is not None else _swm().MUTED,
                )
            if st["pct_id"] is not None:
                canvas.itemconfig(st["pct_id"], text="%.1f%%" % fpct)
            if st["val_id"] is not None:
                canvas.itemconfig(st["val_id"], text=fmt_money(fval, cur))

        # Lejant vurgu şeridi + renk/kalınlık güncelle
        bg_tag = f"donut_leg_bg_{cur}"
        fg_tag = f"donut_leg_fg_{cur}"
        canvas.delete(bg_tag)
        lx = st["lx"]
        right_x = st["right_x"]
        item_h = st["item_h"]
        ly0 = st["ly0"]
        if act is not None and 0 <= act < len(rows):
            ly = ly0 + act * item_h
            _swm().round_rect(
                canvas,
                lx - s(6),
                ly - s(1),
                right_x + s(6),
                ly + item_h - s(2),
                s(5),
                fill=_swm().HOVER,
                tags=(bg_tag,),
            )
            try:
                canvas.tag_lower(bg_tag, fg_tag)
            except tk.TclError:
                pass
        for idx, pct_id in enumerate(st["leg_pct_ids"]):
            is_act = act is not None and act == idx
            canvas.itemconfig(
                pct_id,
                fill=_swm().ACCENT if is_act else _swm().FG,
                font=(mono, 8, "bold" if is_act else "normal"),
            )
            val_id = st["leg_val_ids"][idx]
            if val_id is not None:
                canvas.itemconfig(
                    val_id,
                    fill=_swm().MUTED if is_act else _swm().DIM,
                )
        return True

    def draw_pie(rows: Any, cur: str, y0: float) -> None:
        size = s(134)
        cx = pad + s(14) + size / 2.0
        cy = y0 + size / 2.0 + s(6)
        act = active_by_cur.get(cur)
        photo = _get_donut_photo(cur, act, rows, size)
        img_id: int | None = None
        if photo is not None:
            photos.append(photo)
            img_id = canvas.create_image(
                cx, cy, image=photo, anchor="center", tags=(f"donut_img_{cur}",)
            )
        else:
            # PIL yoksa temiz Tkinter yedeği
            start = 90.0
            multi = len(rows) > 1
            for name, _value, pct in rows:
                extent = -360.0 * pct / 100.0
                if abs(extent) < 0.5:
                    continue
                if pct >= 99.95:
                    canvas.create_oval(
                        cx - size / 2,
                        cy - size / 2,
                        cx + size / 2,
                        cy + size / 2,
                        fill=color_for(name),
                        outline="",
                    )
                else:
                    canvas.create_arc(
                        cx - size / 2,
                        cy - size / 2,
                        cx + size / 2,
                        cy + size / 2,
                        start=start,
                        extent=extent,
                        fill=color_for(name),
                        outline=_swm().RAISED if multi else "",
                        width=3 if multi else 1,
                        style="pieslice",
                    )
                start += extent
            hole = size * 0.62
            canvas.create_oval(
                cx - hole / 2,
                cy - hole / 2,
                cx + hole / 2,
                cy + hole / 2,
                fill=_swm().RAISED,
                outline="",
            )

        # Donut merkez metni: hover'daki dilim yoksa en büyük dilim
        txt_tag = f"donut_txt_{cur}"
        lbl_id: int | None = None
        pct_id: int | None = None
        val_id: int | None = None
        focus_idx = act if (act is not None and 0 <= act < len(rows)) else 0
        if rows:
            fname, fval, fpct = rows[focus_idx]
            fshort = fname if len(fname) <= 8 else fname[:7] + "…"
            lbl_id = canvas.create_text(
                cx,
                cy - s(13),
                text=fshort,
                fill=color_for(fname) if act is not None else _swm().MUTED,
                font=ui_kit.ui_font(7, "bold"),
                tags=(txt_tag,),
            )
            pct_id = canvas.create_text(
                cx,
                cy + s(1),
                text="%.1f%%" % fpct,
                fill=_swm().FG,
                font=(mono, 11, "bold"),
                tags=(txt_tag,),
            )
            if not hidden:
                val_id = canvas.create_text(
                    cx,
                    cy + s(15),
                    text=fmt_money(fval, cur),
                    fill=_swm().DIM,
                    font=(mono, 6),
                    tags=(txt_tag,),
                )

        pie_hits.append(
            {
                "cur": cur,
                "cx": cx,
                "cy": cy,
                "r_in": (size / 2.0) * 0.58,
                "r_out": size / 2.0 + s(4),
                "rows": rows,
            }
        )

        # Sağ lejant: renk chip + sembol + yüzde + alt satırda tutar
        lx = pad + s(14) + size + s(18)
        ly0 = y0 + s(6)
        ly = ly0
        right_x = pad + inner_w - s(12)
        item_h = s(24)
        bg_tag = f"donut_leg_bg_{cur}"
        fg_tag = f"donut_leg_fg_{cur}"
        leg_pct_ids: list[int] = []
        leg_val_ids: list[int | None] = []
        for idx, (name, value, pct) in enumerate(rows):
            is_act = act is not None and act == idx
            if is_act:
                _swm().round_rect(
                    canvas,
                    lx - s(6),
                    ly - s(1),
                    right_x + s(6),
                    ly + item_h - s(2),
                    s(5),
                    fill=_swm().HOVER,
                    tags=(bg_tag,),
                )
            short = name if len(name) <= 10 else name[:9] + "…"
            _swm().round_rect(
                canvas,
                lx,
                ly + s(4),
                lx + s(8),
                ly + s(12),
                s(2),
                fill=color_for(name),
                tags=(fg_tag,),
            )
            canvas.create_text(
                lx + s(13),
                ly + s(8),
                text=short,
                anchor="w",
                fill=_swm().FG,
                font=(mono, 8, "bold"),
                tags=(fg_tag,),
            )
            lp_id = canvas.create_text(
                right_x,
                ly + s(8),
                text="%.1f%%" % pct,
                anchor="e",
                fill=_swm().ACCENT if is_act else _swm().FG,
                font=(mono, 8, "bold" if is_act else "normal"),
                tags=(fg_tag,),
            )
            leg_pct_ids.append(lp_id)
            if not hidden:
                lv_id: int | None = canvas.create_text(
                    lx + s(13),
                    ly + s(18),
                    text=fmt_money(value, cur),
                    anchor="w",
                    fill=_swm().MUTED if is_act else _swm().DIM,
                    font=(mono, 6),
                    tags=(fg_tag,),
                )
            else:
                lv_id = None
            leg_val_ids.append(lv_id)
            row_hits.append(
                {
                    "cur": cur,
                    "idx": idx,
                    "x1": lx - s(6),
                    "y1": ly - s(1),
                    "x2": right_x + s(6),
                    "y2": ly + item_h - s(1),
                }
            )
            ly += item_h

        pie_state[cur] = {
            "img_id": img_id,
            "lbl_id": lbl_id,
            "pct_id": pct_id,
            "val_id": val_id,
            "rows": rows,
            "size": size,
            "lx": lx,
            "ly0": ly0,
            "right_x": right_x,
            "item_h": item_h,
            "leg_pct_ids": leg_pct_ids,
            "leg_val_ids": leg_val_ids,
        }

    def draw() -> None:
        canvas.delete("all")
        photos.clear()
        pie_hits.clear()
        row_hits.clear()
        pie_state.clear()
        paint_seg()
        mode = _var_get("mode", "bar")
        y = s(4)
        if not currencies:
            canvas.create_text(
                pad,
                y + s(10),
                anchor="nw",
                text="Fiyatı bilinen pozisyon yok.",
                fill=_swm().MUTED,
                font=ui_kit.ui_font(9),
            )
            canvas.config(height=y + s(44))
            return
        for cur in currencies:
            rows = data["symbols"][cur]
            group_rows = data["groups"][cur]
            if mode == "pie":
                content_h = pie_height(rows)
            elif mode == "treemap":
                content_h = treemap_height()
            else:
                content_h = s(17) + len(rows) * (row_h + s(3))
                if len(group_rows) > 1:
                    content_h += row_h + len(group_rows) * (row_h + s(3))
            card_top = y
            card_h = s(34) + content_h + s(10)
            _swm().round_rect(
                canvas,
                pad,
                card_top,
                pad + inner_w,
                card_top + card_h,
                s(10),
                fill=_swm().RAISED,
                outline=_swm().DIVIDER,
            )
            total_txt = "gizli" if hidden else fmt_money(data["by_currency"][cur], cur)
            head_txt = "%s · %d varlık" % (cur, len(rows))
            if unified_badge and unified_badge != cur:
                head_txt += " · %s" % unified_badge
            canvas.create_text(
                pad + s(12),
                card_top + s(16),
                text=head_txt,
                anchor="w",
                fill=_swm().AMBER,
                font=ui_kit.ui_font(8, "bold"),
            )
            canvas.create_text(
                pad + inner_w - s(12),
                card_top + s(16),
                text=total_txt,
                anchor="e",
                fill=_swm().FG,
                font=(mono, 9, "bold"),
            )
            canvas.create_line(
                pad + s(12),
                card_top + s(28),
                pad + inner_w - s(12),
                card_top + s(28),
                fill=_swm().DIVIDER,
            )
            cy = card_top + s(34)
            if mode == "pie":
                draw_pie(rows, cur, cy)
            elif mode == "treemap":
                draw_treemap(rows, cur, cy)
            else:
                cy = draw_stacked_strip(rows, cy)
                cy = draw_bars(rows, cur, cy)
                if len(group_rows) > 1:
                    canvas.create_text(
                        pad + s(12),
                        cy + row_h / 2.0,
                        text="GRUPLAR",
                        anchor="w",
                        fill=_swm().MUTED,
                        font=ui_kit.ui_font(7, "bold"),
                    )
                    cy += row_h
                    draw_bars(group_rows, cur, cy, group=True)
            y = card_top + card_h + s(10)
        canvas.config(height=y + s(4))

    def _hit_test(ex: float, ey: float) -> tuple[str | None, int | None]:
        for rh in row_hits:
            if rh["x1"] <= ex <= rh["x2"] and rh["y1"] <= ey <= rh["y2"]:
                return rh["cur"], rh["idx"]
        for ph in pie_hits:
            dx = ex - ph["cx"]
            dy = ey - ph["cy"]
            dist = math.hypot(dx, dy)
            if ph["r_in"] <= dist <= ph["r_out"]:
                # Saat 12 = 0°, saat yönünde 0..360°
                deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
                acc = 0.0
                for idx, (_name, _val, pct) in enumerate(ph["rows"]):
                    sweep = 360.0 * max(0.0, pct) / 100.0
                    if acc <= deg <= acc + sweep:
                        return ph["cur"], idx
                    acc += sweep
        return None, None

    def _set_cursor(shape: str) -> None:
        if cursor_state["shape"] != shape:
            cursor_state["shape"] = shape
            canvas.config(cursor=shape)

    def _apply_hover(new_map: dict[str, int | None]) -> None:
        old_map = dict(active_by_cur)
        if new_map == old_map:
            return
        active_by_cur.clear()
        active_by_cur.update(new_map)
        _set_cursor("hand2" if new_map else "")
        if _var_get("mode", "bar") == "pie":
            affected = set(old_map) | set(new_map)
            if affected and all(_update_pie_hover(c) for c in affected):
                return
        draw()

    def on_motion(event: tk.Event) -> None:
        cur, idx = _hit_test(event.x, event.y)
        new_map: dict[str, int | None] = {cur: idx} if cur is not None else {}
        _apply_hover(new_map)

    def on_leave(_event: tk.Event) -> None:
        if active_by_cur:
            _apply_hover({})

    def on_click(event: tk.Event) -> None:
        cur, idx = _hit_test(event.x, event.y)
        if cur is None or idx is None:
            return
        rows = data["symbols"].get(cur) or []
        if 0 <= idx < len(rows):
            sym = rows[idx][0]
            if sym and hasattr(self, "open_detail"):
                self.open_detail(sym)

    canvas.bind("<Motion>", on_motion)
    canvas.bind("<Leave>", on_leave)
    canvas.bind("<Button-1>", on_click)
    # Test / programatik inceleme için yardımcı referanslar
    dlg._alloc_draw = draw  # type: ignore[attr-defined]
    dlg._alloc_photos = photos  # type: ignore[attr-defined]
    dlg._alloc_donut_cache = donut_cache  # type: ignore[attr-defined]
    dlg._alloc_canvas = canvas  # type: ignore[attr-defined]
    dlg._alloc_row_hits = row_hits  # type: ignore[attr-defined]
    dlg._alloc_pie_hits = pie_hits  # type: ignore[attr-defined]
    dlg._alloc_on_motion = on_motion  # type: ignore[attr-defined]
    dlg._alloc_on_leave = on_leave  # type: ignore[attr-defined]
    dlg._alloc_on_click = on_click  # type: ignore[attr-defined]
    dlg._alloc_pick = pick  # type: ignore[attr-defined]
    dlg._alloc_toggle_tm_color = toggle_tm_color  # type: ignore[attr-defined]
    dlg._alloc_tm_btn = tm_color_btn  # type: ignore[attr-defined]
    dlg._alloc_data = data  # type: ignore[attr-defined]
    draw()
    return dlg
