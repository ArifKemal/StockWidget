"""Detay paneli haber rayı çizimi.

`detail_panel.py`'den ayrıldı; ilk parametre DetailPanel örneğidir. Canvas
çizimi ve hover/tıklama etiketleri burada kalır, tercih/ağ/cache yaşam döngüsü
panelde kalır.
"""

import sys
import tkinter as tk
from typing import Any
import ui_kit

import i18n
from news import NEWS_MAX, format_item_time, source_color, source_initial


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def draw_news(self, x1: float, x2: float, H: Any) -> None:
    c, s = self.canvas, self.s
    compact = self.news_density == "compact"
    count = len(self.news_items)
    hdr_id = c.create_text(
        x1,
        s(20),
        text="HABERLER",
        anchor="w",
        fill=_swm().MUTED,
        font=ui_kit.ui_font(8, "bold"),
        tags=("newsheader",),
    )
    if count:
        hbox = c.bbox(hdr_id)
        cx = (hbox[2] + s(6)) if hbox else (x1 + s(58))
        c.create_text(
            cx,
            s(20),
            text=str(count),
            anchor="w",
            fill=_swm().DIM,
            font=ui_kit.ui_font(8, "bold"),
            tags=("newscount",),
        )
    c.create_text(
        x2,
        s(20),
        text="↻",
        anchor="e",
        fill=_swm().ACCENT if not self.news_loading else _swm().DIM,
        font=ui_kit.ui_font(12),
        tags=("newsrefresh",),
    )
    if not getattr(self, "news_collapsed", False):
        c.create_text(
            x2 - s(18),
            s(20),
            text="›" if self.news_side == "right" else "‹",
            anchor="e",
            fill=_swm().DIM,
            font=ui_kit.ui_font(11),
            tags=("newscollapse",),
        )
    src = self.news_source or "—"
    age = format_item_time(self.news_ts)
    head_meta = src + ((" · " + i18n.tr(age)) if age else "")
    c.create_text(
        x1,
        s(39),
        text=head_meta,
        anchor="w",
        fill=_swm().DIM,
        font=ui_kit.ui_font(8),
        tags=("newssource",),
    )
    if self.news_loading:
        # İskelet: gerçek başlık gelene kadar panel boş görünmesin.
        for i in range(3):
            yy = s(58 + i * 19)
            _swm().round_rect(
                c,
                x1,
                yy,
                x2 - s(i * 18),
                yy + s(7),
                s(3),
                fill=_swm().RAISED,
                tags=("newsstatus",),
            )
        return
    if self.news_error and not self.news_items:
        c.create_text(
            x1,
            s(70),
            text="⚠",
            anchor="w",
            fill=_swm().AMBER,
            font=ui_kit.ui_font(12),
        )
        c.create_text(
            x1 + s(20),
            s(70),
            text="haber bulunamadı",
            anchor="w",
            fill=_swm().MUTED,
            font=ui_kit.ui_font(8),
        )
        c.create_text(
            x1 + s(20),
            s(90),
            text="tekrar dene",
            anchor="w",
            fill=_swm().ACCENT,
            font=ui_kit.ui_font(8, "underline"),
            tags=("newsretry",),
        )
        return
    if not self.news_items:
        c.create_text(
            x1,
            s(70),
            text="haber yok",
            anchor="w",
            fill=_swm().DIM,
            font=ui_kit.ui_font(8),
        )
        return

    items = self.news_items[:NEWS_MAX]
    lead_h = s(66 if not compact else 56)
    row_h = s(52 if not compact else 44)
    y = s(54)
    display_i = 0
    for i, item in enumerate(items):
        title = (item.get("title") or "").strip()
        if not title:
            continue
        lead = display_i == 0
        display_i += 1
        tag = "newsi%d" % i
        bg_tag = "newsbg%d" % i
        title_tag = "newstitle%d" % i
        arrow_tag = "newsarrow%d" % i
        h = lead_h if lead else row_h
        bg = c.create_rectangle(
            x1 - s(4),
            y - s(2),
            x2,
            y + h,
            fill=_swm().CARD,
            outline="",
            tags=(bg_tag, tag),
        )
        accent_id = c.create_rectangle(
            x1 - s(4),
            y - s(2),
            x1 - s(2),
            y + h,
            fill=_swm().CARD,
            outline="",
            tags=(bg_tag, tag),
        )
        source = item.get("source") or ""
        color = source_color(source)
        logo = s(14 if lead else 11)
        _swm().round_rect(
            c,
            x1,
            y + s(1),
            x1 + logo,
            y + s(1) + logo,
            s(3),
            fill=_swm().blend_color(color, _swm().CARD, 0.72),
            tags=(bg_tag, tag),
        )
        c.create_text(
            x1 + logo / 2.0,
            y + s(1) + logo / 2.0,
            text=source_initial(source),
            fill=color,
            font=ui_kit.ui_font(8, "bold"),
            tags=(bg_tag, tag),
        )
        tx = x1 + logo + s(7 if lead else 5)
        tw = max(s(60), x2 - tx - s(14))
        tid = c.create_text(
            tx,
            y,
            text=title,
            anchor="nw",
            width=tw,
            fill=_swm().FG,
            font=ui_kit.ui_font(8, "bold" if lead else "normal"),
            tags=(title_tag, bg_tag, tag, "newsitem"),
        )
        box = c.bbox(tid)
        bottom = box[3] if box else y + (s(32) if lead else s(24))
        stamp = i18n.tr(format_item_time(item.get("ts") or 0))
        meta = source
        if stamp:
            meta = (meta + " · " + stamp).strip(" ·")
        item_bottom = bottom
        if meta:
            mid = c.create_text(
                tx,
                bottom + s(2),
                text=meta,
                anchor="nw",
                fill=_swm().DIM,
                font=ui_kit.ui_font(8),
                tags=(bg_tag, tag),
            )
            mbox = c.bbox(mid)
            if mbox:
                item_bottom = max(item_bottom, mbox[3])
            else:
                item_bottom = bottom + s(14)
        card_bottom = item_bottom + s(3)
        c.coords(bg, x1 - s(4), y - s(2), x2, card_bottom)
        c.coords(accent_id, x1 - s(4), y - s(2), x1 - s(2), card_bottom)
        c.create_text(
            x2 - s(2),
            (y + item_bottom) / 2.0,
            text="›",
            anchor="e",
            fill=_swm().DIM,
            font=ui_kit.ui_font(10),
            tags=(arrow_tag, bg_tag, tag),
        )
        # Bir sonraki kartın arka planı meta satırını kesmesin.
        y = card_bottom + (s(7) if lead else s(5 if not compact else 3))
        url = item.get("url") or ""

        def open_item(_event: Any, u: Any=url) -> None:
            self._open_news(u)

        def enter_item(_event: Any, b: Any=bg, a: Any=accent_id, t: Any=title_tag, ar: Any=arrow_tag) -> None:
            changes: tuple[tuple[int, dict[str, Any]], ...] = (
                (b, {"fill": _swm().RAISED}),
                (a, {"fill": _swm().ACCENT}),
                (ar, {"fill": _swm().ACCENT}),
            )
            for item_id, kwargs in changes:
                try:
                    c.itemconfig(item_id, **kwargs)
                except tk.TclError:
                    pass
            try:
                c.itemconfig(t, fill=_swm().ACCENT)
            except tk.TclError:
                pass

        def leave_item(_event: Any, b: Any=bg, a: Any=accent_id, t: Any=title_tag, ar: Any=arrow_tag) -> None:
            changes: tuple[tuple[int, dict[str, Any]], ...] = (
                (b, {"fill": _swm().CARD}),
                (a, {"fill": _swm().CARD}),
                (ar, {"fill": _swm().DIM}),
            )
            for item_id, kwargs in changes:
                try:
                    c.itemconfig(item_id, **kwargs)
                except tk.TclError:
                    pass
            try:
                c.itemconfig(t, fill=_swm().FG)
            except tk.TclError:
                pass

        c.tag_bind(tag, "<Button-1>", open_item)
        c.tag_bind(tag, "<Enter>", enter_item)
        c.tag_bind(tag, "<Leave>", leave_item)
        if y > H - s(30):
            break
    footer = ("%d haber" % count) if count else ""
    c.create_text(
        x1,
        H - s(16),
        text=footer,
        anchor="w",
        fill=_swm().DIM,
        font=ui_kit.ui_font(8),
        tags=("newsfooter",),
    )

