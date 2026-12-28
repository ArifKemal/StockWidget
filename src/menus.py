"""Sağ tık menüleri: ana menü, grup/liste/sıralama/hızlı çıkar, satır menüsü.

`stock_widget.py`'den ayrılan menü kurulum fonksiyonları; ilk parametre
`self` — StockWidget örneği. Renkler `_swm()` ile çağrı anında okunur.
"""

import sys
import tkinter as tk
from functools import partial
from typing import Any, Callable  # noqa: F401

from formatting import fmt_money
from portfolio_logic import alarm_quote

import logging

log = logging.getLogger("stockwidget")  # ana modülle aynı logger nesnesi


def _swm() -> Any:
    """Ana modül nesnesi — script modunda __main__ ile aynıdır."""
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def _build_menu(self) -> None:
    m = tk.Menu(
        self.root,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
        activeforeground=_swm().FG,
        bd=0,
    )
    self.menu = m
    m.add_command(label="Ayarlar…", command=self.open_settings_editor)
    m.add_command(label="Tema & Düzen Stüdyosu…", command=self.open_theme_studio)
    m.add_separator()
    m.add_command(label="Sembol ekle / çıkar…", command=self.open_symbol_editor)

    self.watchlist_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    self._refresh_watchlist_menu()
    m.add_cascade(label="Listeler", menu=self.watchlist_menu)

    self.group_var = tk.StringVar(value=self.cfg.get("group_filter") or "")
    self.group_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    self._refresh_group_menu()
    m.add_cascade(label="Grup", menu=self.group_menu)

    self.sort_var = tk.StringVar(value=self.cfg.get("sort_mode", "manual"))
    self.sort_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    for label, mode in (
        ("Elle", "manual"),
        ("Değişim %", "change"),
        ("Sembol", "symbol"),
        ("Portföy değeri", "value"),
    ):
        self.sort_menu.add_radiobutton(
            label=label,
            value=mode,
            variable=self.sort_var,
            command=partial(self.set_sort_mode, mode),
        )
    m.add_cascade(label="Sıralama", menu=self.sort_menu)

    self.remove_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    m.add_cascade(label="Hızlı çıkar", menu=self.remove_menu)
    m.add_separator()

    # Portföy alt menüsü: pozisyonlar, dağılım, korelasyon, gizlilik
    self.portfolio_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    self.portfolio_menu.add_command(
        label="Pozisyonlar…", command=self.open_portfolio_editor
    )
    self.portfolio_menu.add_command(
        label="Dağılım…", command=self.open_portfolio_allocation
    )
    self.portfolio_menu.add_command(
        label="Korelasyon matrisi…", command=self.open_correlation_matrix
    )
    self.portfolio_menu.add_command(
        label="Yaklaşan olaylar…", command=self.open_catalysts_dialog
    )
    self.portfolio_menu.add_separator()
    self.privacy_var = tk.BooleanVar(value=bool(self.cfg.get("hide_portfolio_amount")))
    self.portfolio_menu.add_checkbutton(
        label="Miktarı gizle",
        variable=self.privacy_var,
        command=lambda: self.set_portfolio_privacy(self.privacy_var.get()),
    )
    m.add_cascade(label="Portföy", menu=self.portfolio_menu)

    # Alarm alt menüsü: düzenle + susturma kontrolleri
    self.alarm_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
    )
    self.alarm_menu.add_command(label="Alarmlar…", command=self.open_alarm_editor)
    self.alarm_menu.add_command(
        label="1 saat sustur", command=lambda: self.mute_alarms(60)
    )
    self.alarm_menu.add_command(label="Susturmayı kaldır", command=self.unmute_alarms)
    m.add_cascade(label="Alarmlar", menu=self.alarm_menu)
    m.add_separator()

    self.focus_var = tk.BooleanVar(value=bool(self.cfg.get("focus_mode")))
    m.add_checkbutton(
        label="Odak modu", variable=self.focus_var, command=self.toggle_focus
    )
    self.macro_var = tk.BooleanVar(value=bool(self.cfg.get("macro_strip")))
    m.add_checkbutton(
        label="Makro şerit", variable=self.macro_var, command=self.toggle_macro_strip
    )
    m.add_command(label="Yenile", command=self.refresh_now)
    end_index = m.index("end")
    self._menu_update_index = end_index + 1 if end_index is not None else 0
    m.add_command(label="Güncelleme denetle…", command=self.check_updates)
    m.add_separator()
    m.add_command(label="Gizle", command=self.hide_window)
    m.add_command(label="Çıkış", command=self.exit_app)

    self.row_menu = tk.Menu(
        self.root,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
        activeforeground=_swm().FG,
        bd=0,
    )


def _refresh_group_menu(self) -> None:
    if not hasattr(self, "group_menu"):
        return
    self.group_menu.delete(0, "end")
    self.group_menu.add_radiobutton(
        label="Tümü",
        value="",
        variable=self.group_var,
        command=partial(self.set_group_filter, ""),
    )
    names = sorted({g for g in (self.cfg.get("symbol_groups") or {}).values() if g})
    for name in names:
        self.group_menu.add_radiobutton(
            label=name,
            value=name,
            variable=self.group_var,
            command=partial(self.set_group_filter, name),
        )


def _refresh_watchlist_menu(self) -> None:
    menu = getattr(self, "watchlist_menu", None)
    if menu is None:
        return
    menu.delete(0, "end")
    lists = self.cfg.get("watchlists") or {}
    current = tuple(self.cfg.get("symbols") or [])
    for name in sorted(lists):
        symbols = lists[name]
        label = ("● " if tuple(symbols) == current else "○ ") + name
        menu.add_command(label=label, command=partial(self.switch_watchlist, name))
    if lists:
        menu.add_separator()
        for name in sorted(lists):
            menu.add_command(
                label="Sil: " + name, command=partial(self.delete_watchlist, name)
            )
        menu.add_separator()
    menu.add_command(
        label="Geçerli listeyi kaydet…", command=self.save_watchlist_dialog
    )


def _style_menus(self) -> None:
    for attr in (
        "menu",
        "remove_menu",
        "sort_menu",
        "group_menu",
        "watchlist_menu",
        "portfolio_menu",
        "alarm_menu",
        "row_menu",
    ):
        mm = getattr(self, attr, None)
        if mm is None:
            continue
        try:
            mm.configure(
                bg=_swm().MENU_BG,
                fg=_swm().FG,
                activebackground=_swm().MENU_ACTIVE,
                activeforeground=_swm().FG,
            )
        except tk.TclError:
            pass


def _build_row_menu(self, sym: str) -> tk.Menu:
    """Satır sağ tık menüsü: alarm, elle sıralama, kopyalama, Yahoo."""
    m = self.row_menu
    m.delete(0, "end")
    m.add_command(
        label="%s · Alarm kur…" % sym, command=lambda: self.open_alarm_editor(sym)
    )
    rec = (self.cfg.get("positions") or {}).get(sym) or {}
    if rec.get("target"):
        m.add_command(
            label="Hedef fiyata alarm kur (%s)"
            % fmt_money(rec["target"], (self.last.get(sym) or {}).get("currency")),
            command=lambda: self._set_target_alarm(sym),
        )
    if self.cfg.get("focus_mode"):
        m.add_command(label="Odak modundan çık", command=self.toggle_focus)
    else:
        m.add_command(
            label="Sadece bunu göster", command=lambda: self.set_focus_symbol(sym)
        )
    color_menu = tk.Menu(
        m,
        tearoff=0,
        bg=_swm().MENU_BG,
        fg=_swm().FG,
        activebackground=_swm().MENU_ACTIVE,
        activeforeground=_swm().FG,
        bd=0,
    )

    def color_command(col: str | None) -> Callable[[], None]:
        return lambda: self.set_symbol_color(sym, col)

    for name, color in (
        ("Otomatik", None),
        ("Mavi", "#0095ff"),
        ("Amber", "#ffbe0b"),
        ("Mor", "#b44cff"),
        ("Turkuaz", "#00e8c6"),
        ("Pembe", "#ff2a7a"),
        ("Yeşil", "#22f06a"),
    ):
        color_menu.add_command(label=name, command=color_command(color))
    m.add_cascade(label="Satır rengi", menu=color_menu)
    m.add_command(label="Etiket/grup…", command=self.open_group_editor)
    m.add_separator()
    symbols = self.cfg.get("symbols") or []
    pos = symbols.index(sym) if sym in symbols else -1
    m.add_command(
        label="Yukarı taşı",
        state="normal" if pos > 0 else "disabled",
        command=lambda: self._move_symbol(sym, -1),
    )
    m.add_command(
        label="Aşağı taşı",
        state="normal" if 0 <= pos < len(symbols) - 1 else "disabled",
        command=lambda: self._move_symbol(sym, 1),
    )
    m.add_separator()
    m.add_command(label="Sembolü kopyala", command=lambda: self.copy_text(sym))
    info = self.last.get(sym) or {}
    price, _ = alarm_quote(info, self.cfg.get("extended_hours", True))
    if price is not None:
        m.add_command(
            label="Fiyatı kopyala",
            command=lambda: self.copy_text(fmt_money(price, info.get("currency"))),
        )
    m.add_command(label="SEC Röntgen…", command=lambda: self.open_sec_xray(sym))
    m.add_command(label="Yahoo Finance'te aç", command=lambda: self.open_yahoo(sym))
    if rec.get("target"):
        m.add_command(
            label="Hedef: %s" % fmt_money(rec["target"], info.get("currency")),
            state="disabled",
        )
    if rec.get("note"):
        m.add_command(label="Not: %s" % rec["note"], state="disabled")
    m.add_separator()
    # Satır sağ tık menüsünde de ana uygulama pencereleri erişilebilir
    # olsun; yoksa Ayarlar yalnızca boş alana sağ tıkta kalıyordu.
    m.add_command(label="Ayarlar…", command=self.open_settings_editor)
    m.add_command(label="Semboller…", command=self.open_symbol_editor)
    m.add_command(label="Portföy…", command=self.open_portfolio_editor)
    m.add_command(label="Gruplar…", command=self.open_group_editor)
    m.add_separator()
    m.add_command(label="Listeden çıkar", command=lambda: self.remove_symbol(sym))
    return m
