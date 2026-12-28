"""Tema & Düzen Stüdyosu diyaloğu (2 sekmeli canlı editör: Tema | Düzen).

İlk parametre `StockWidget` örneğidir ve ana sınıfa `open_theme_studio`
metodu olarak bağlanır. Her değişiklik gerçek widget üzerinde anlık önizlenir;
İptal/Esc önceki durumu eksiksiz geri yükler.
"""

from __future__ import annotations

import copy
import ctypes
from functools import partial
import sys
import tkinter as tk
from tkinter import colorchooser, filedialog, ttk
import tkinter.font as tkfont
from typing import Any

import i18n
import theme_engine
import ui_kit


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


_SEED_LABELS: tuple[tuple[str, str], ...] = (
    ("card", "Arka plan"),
    ("fg", "Metin"),
    ("accent", "Vurgu"),
    ("green", "Yükseliş"),
    ("red", "Düşüş"),
    ("amber", "Uyarı"),
)

_DERIVED_KEYS: tuple[str, ...] = tuple(
    k for k in theme_engine.THEME_TOKEN_KEYS if k not in theme_engine.SEED_KEYS
)

_LAYOUT_TOGGLES: tuple[tuple[str, str], ...] = (
    ("show_color_stripe", "Sol renk şeridi"),
    ("show_sparkline", "Sparkline grafiği"),
    ("show_spark_volume", "Mini hacim"),
    ("show_company_name", "Şirket adı"),
    ("show_row_pl", "Satır K/Z %"),
    ("show_portfolio_footer", "Portföy alt şeridi"),
)


def _installed_fonts(root: tk.Misc, curated: tuple[str, ...]) -> list[str]:
    """Sistemde kurulu olan seçilmiş yazı tiplerini sırayla döndürür."""
    try:
        available = {f.lower(): f for f in tkfont.families(root)}
    except tk.TclError:
        return list(curated)
    found = [available[name.lower()] for name in curated if name.lower() in available]
    return found or list(curated[:4])


def open_theme_studio(self, initial_tab: str = "theme") -> tk.Toplevel:
    """Canlı Tema & Düzen Stüdyosu penceresini açar."""
    existing = getattr(self, "_studio_dlg", None)
    if existing is not None and existing.winfo_exists():
        existing.deiconify()
        existing.lift()
        existing.focus_set()
        return existing

    sw = _swm()
    s = self.s
    dlg = tk.Toplevel(self.root)
    self._studio_dlg = dlg
    dlg.configure(bg=sw.CARD)
    dlg.attributes("-topmost", True)
    dlg.title("Tema & Düzen Stüdyosu")
    dlg.resizable(False, False)
    try:
        dlg.iconbitmap(sw.ICON_FILE)
    except tk.TclError:
        pass
    ui_kit.dark_title_bar(dlg)

    # İptal / Esc için tam anlık görüntü
    orig_snapshot: dict[str, Any] = {
        "theme": str(self.cfg.get("theme", "gece")),
        "custom_themes": copy.deepcopy(self.cfg.get("custom_themes") or {}),
        "density": str(self.cfg.get("density", "normal")),
    }
    for k, default in theme_engine.LAYOUT_DEFAULTS.items():
        orig_snapshot[k] = self.cfg.get(k, default)

    committed = {"saved": False}

    # Aktif düzenleme durumu
    cur_theme_key = str(self.cfg.get("theme", "gece"))
    all_pals = sw.all_palettes(self.cfg)
    base_pal = dict(all_pals.get(cur_theme_key) or sw.PALETTES["gece"])
    cur_customs: dict[str, dict[str, Any]] = copy.deepcopy(
        self.cfg.get("custom_themes") or {}
    )
    suffix = " Custom" if i18n.get_language() == "en" else " Özel"
    init_label = (
        cur_customs[cur_theme_key]["label"]
        if cur_theme_key in cur_customs
        else (i18n.tr(sw.theme_label(cur_theme_key, self.cfg)) + suffix)
    )

    state: dict[str, Any] = {
        "tab": "layout" if initial_tab == "layout" else "theme",
        "active_key": cur_theme_key,
        "seeds": theme_engine.extract_seeds(base_pal),
        "preset_overrides": {
            k: base_pal[k]
            for k in _DERIVED_KEYS
            if k in base_pal
            and base_pal[k].lower()
            != theme_engine.derive_palette(theme_engine.extract_seeds(base_pal))[k].lower()
        },
        "overrides": {},
        "theme_dirty": False,
        "custom_themes": cur_customs,
        "advanced_open": False,
        "layout": {
            "density": str(self.cfg.get("density", "normal")),
            **{
                k: self.cfg.get(k, default)
                for k, default in theme_engine.LAYOUT_DEFAULTS.items()
            },
        },
    }

    def _current_palette() -> dict[str, str]:
        merged = dict(state["preset_overrides"])
        merged.update(state["overrides"])
        return theme_engine.derive_palette(state["seeds"], overrides=merged)

    def _nudge_beside_widget() -> None:
        if not dlg.winfo_exists():
            return
        try:
            sm = ctypes.windll.user32.GetSystemMetrics
            scr_w = sm(0)
            wx = self.root.winfo_rootx()
            ww = self.root.winfo_width()
            dx, dy = dlg.winfo_x(), dlg.winfo_y()
            dw = dlg.winfo_width()
            if dx >= wx and dx < wx + ww + s(10) and wx + ww + s(14) + dw <= scr_w - s(8):
                dlg.geometry("+%d+%d" % (wx + ww + s(14), dy))
        except (tk.TclError, AttributeError):
            pass

    def _apply_live() -> None:
        pal_override = _current_palette() if state["theme_dirty"] else None
        self.apply_studio_state(
            theme_key=state["active_key"],
            custom_themes=state["custom_themes"],
            layout_updates=state["layout"],
            palette_override=pal_override,
            persist=False,
        )
        _nudge_beside_widget()

    def _revert_and_close() -> None:
        if not committed["saved"]:
            self.apply_studio_state(
                theme_key=orig_snapshot["theme"],
                custom_themes=orig_snapshot["custom_themes"],
                layout_updates={
                    "density": orig_snapshot["density"],
                    **{k: orig_snapshot[k] for k in theme_engine.LAYOUT_DEFAULTS},
                },
                palette_override=None,
                persist=False,
            )
        try:
            dlg.destroy()
        except tk.TclError:
            pass

    dlg.protocol("WM_DELETE_WINDOW", _revert_and_close)
    dlg.bind("<Escape>", lambda _ev: _revert_and_close())
    dlg.bind(
        "<Destroy>",
        lambda ev: setattr(self, "_studio_dlg", None) if ev.widget is dlg else None,
    )

    # ── Başlık + Sekme çubuğu ──
    head = ui_kit.dialog_header(
        dlg,
        "Tema & Düzen Stüdyosu",
        pad=s(16),
        subtitle="Değişiklikler widget üzerinde canlı önizlenir · Esc iptal eder.",
    )
    tab_bar = tk.Frame(head, bg=sw.CARD)
    tab_bar.pack(side="right", anchor="n")
    tab_btns: dict[str, tk.Button] = {}

    status_var = tk.StringVar(dlg, value="")

    def _set_status(msg: str, color: str | None = None) -> None:
        status_var.set(i18n.tr(msg))
        try:
            status_lbl.config(fg=color or sw.DIM)
        except tk.TclError:
            pass

    content_host = tk.Frame(dlg, bg=sw.CARD)
    content_host.pack(fill="both", expand=True, padx=s(16))

    theme_frame = tk.Frame(content_host, bg=sw.CARD)
    layout_frame = tk.Frame(content_host, bg=sw.CARD)

    def _sync_tabs() -> None:
        for tkey, btn in tab_btns.items():
            active = state["tab"] == tkey
            btn.config(
                bg=sw.ACCENT if active else sw.BTN,
                fg=ui_kit.contrast_fg(sw.ACCENT) if active else sw.MUTED,
                font=ui_kit.ui_font(8, "bold" if active else ""),
            )
        theme_frame.pack_forget()
        layout_frame.pack_forget()
        if state["tab"] == "theme":
            theme_frame.pack(fill="both", expand=True)
        else:
            layout_frame.pack(fill="both", expand=True)
        _fit_dialog(reposition=False)

    def _switch_tab(tab_key: str) -> None:
        state["tab"] = tab_key
        _sync_tabs()

    for tkey, tlbl in (("theme", "Tema"), ("layout", "Düzen")):
        b = ui_kit.modern_button(
            tab_bar,
            text=tlbl,
            bg=sw.BTN,
            fg=sw.MUTED,
            font=ui_kit.ui_font(8),
            padx=s(10),
            pady=s(3),
            command=partial(_switch_tab, tkey),
        )
        b.pack(side="left", padx=(s(4), 0))
        tab_btns[tkey] = b

    # =========================================================================
    # SEKME 1: TEMA STÜDYOSU
    # =========================================================================
    preset_card = ui_kit.modern_card(theme_frame)
    preset_card.pack(fill="x", pady=(0, s(8)))

    row_top = tk.Frame(preset_card, bg=sw.RAISED)
    row_top.pack(fill="x", padx=s(10), pady=(s(8), s(4)))
    tk.Label(
        row_top,
        text="TEMA ŞABLONU",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(side="left")

    contrast_lbl = tk.Label(
        row_top,
        text="",
        bg=sw.RAISED,
        fg=sw.GREEN,
        font=ui_kit.ui_font(7, "bold"),
        anchor="e",
    )
    contrast_lbl.pack(side="right")

    row_pick = tk.Frame(preset_card, bg=sw.RAISED)
    row_pick.pack(fill="x", padx=s(10), pady=(0, s(6)))

    ui_kit._ensure_ttk_style()
    source_var = tk.StringVar(dlg)
    source_map: dict[str, str] = {}
    source_combo = ttk.Combobox(
        row_pick,
        textvariable=source_var,
        state="readonly",
        width=18,
        font=ui_kit.ui_font(8),
    )
    source_combo.pack(side="left", padx=(0, s(6)))

    name_var = tk.StringVar(dlg, value=init_label)
    name_entry = ui_kit.modern_entry(
        row_pick,
        textvariable=name_var,
        bg=sw.CARD,
        fg=sw.FG,
        font=ui_kit.ui_font(8),
        width=16,
    )
    name_entry.pack(side="left", fill="x", expand=True, padx=(0, s(6)), ipady=s(2))

    # Swatch + entry referansları
    seed_swatches: dict[str, tk.Label] = {}
    seed_vars: dict[str, tk.StringVar] = {}
    adv_swatches: dict[str, tk.Label] = {}
    adv_vars: dict[str, tk.StringVar] = {}
    syncing_entries = {"flag": False}

    def _update_contrast_badge() -> None:
        pal = _current_palette()
        ratio, level = theme_engine.wcag_level(pal["fg"], pal["card"])
        if level == "LOW":
            contrast_lbl.config(
                text=i18n.tr("⚠ Düşük kontrast %.1f:1") % ratio,
                fg=sw.AMBER,
            )
        else:
            contrast_lbl.config(
                text=i18n.tr("Kontrast %.1f:1 · %s") % (ratio, level),
                fg=sw.GREEN,
            )

    def _refresh_color_widgets() -> None:
        syncing_entries["flag"] = True
        try:
            pal = _current_palette()
            for k in theme_engine.SEED_KEYS:
                val = pal[k]
                if k in seed_vars:
                    seed_vars[k].set(val)
                if k in seed_swatches:
                    seed_swatches[k].config(bg=val)
            for k in _DERIVED_KEYS:
                val = pal[k]
                if k in adv_vars:
                    adv_vars[k].set(val)
                if k in adv_swatches:
                    adv_swatches[k].config(bg=val)
        finally:
            syncing_entries["flag"] = False
        _update_contrast_badge()

    def _rebuild_source_combo() -> None:
        source_map.clear()
        labels: list[str] = []
        for k in sw.THEME_ORDER:
            lbl = i18n.tr(sw.THEME_LABEL[k])
            source_map[lbl] = k
            labels.append(lbl)
        for k, entry in state["custom_themes"].items():
            lbl = "★ " + str(entry.get("label") or k)
            source_map[lbl] = k
            labels.append(lbl)
        source_combo["values"] = labels
        active = state["active_key"]
        for lbl, k in source_map.items():
            if k == active:
                source_var.set(lbl)
                break
        is_custom = active in state["custom_themes"]
        del_btn.config(state="normal" if is_custom else "disabled")

    def _load_theme_key(tkey: str) -> None:
        pals = dict(sw.PALETTES)
        for ck, centry in state["custom_themes"].items():
            pals[ck] = centry["palette"]
        pal = pals.get(tkey)
        if not pal:
            return
        state["active_key"] = tkey
        seeds = theme_engine.extract_seeds(pal)
        derived = theme_engine.derive_palette(seeds)
        state["seeds"] = seeds
        state["preset_overrides"] = {
            k: pal[k]
            for k in _DERIVED_KEYS
            if k in pal and pal[k].lower() != derived[k].lower()
        }
        state["overrides"] = {}
        state["theme_dirty"] = False
        if tkey in state["custom_themes"]:
            name_var.set(state["custom_themes"][tkey]["label"])
        else:
            suf = " Custom" if i18n.get_language() == "en" else " Özel"
            name_var.set(i18n.tr(sw.THEME_LABEL.get(tkey, tkey)) + suf)
        _refresh_color_widgets()
        _rebuild_source_combo()
        _apply_live()

    def _on_source_select(_ev: Any = None) -> None:
        tkey = source_map.get(source_var.get())
        if tkey:
            _load_theme_key(tkey)

    source_combo.bind("<<ComboboxSelected>>", _on_source_select)

    def _save_as_custom() -> None:
        raw_name = name_var.get().strip()[:24]
        if not raw_name:
            _set_status("Önce bir tema adı gir.", sw.AMBER)
            return
        cur_key = state["active_key"]
        # Mevcut özel temanın adı değişmediyse üstüne yaz; aksi halde yeni slug
        if (
            cur_key in state["custom_themes"]
            and state["custom_themes"][cur_key]["label"].lower() == raw_name.lower()
        ):
            target_key = cur_key
        else:
            target_key = theme_engine.slugify_theme_name(raw_name)
        if (
            target_key not in state["custom_themes"]
            and len(state["custom_themes"]) >= theme_engine.MAX_CUSTOM_THEMES
        ):
            _set_status("En fazla 20 özel tema kaydedilebilir.", sw.RED)
            return
        state["custom_themes"][target_key] = {
            "label": raw_name,
            "palette": _current_palette(),
        }
        state["active_key"] = target_key
        state["theme_dirty"] = False
        _rebuild_source_combo()
        _apply_live()
        _set_status("Özel tema hazır: %s" % raw_name, sw.GREEN)

    def _delete_custom() -> None:
        cur_key = state["active_key"]
        if cur_key not in state["custom_themes"]:
            return
        removed_lbl = state["custom_themes"][cur_key]["label"]
        del state["custom_themes"][cur_key]
        _load_theme_key("gece")
        _set_status("Tema silindi: %s" % removed_lbl, sw.MUTED)

    def _copy_json() -> None:
        txt = theme_engine.export_theme_json(
            name_var.get().strip() or "Custom", _current_palette()
        )
        try:
            dlg.clipboard_clear()
            dlg.clipboard_append(txt)
            _set_status("Tema JSON panoya kopyalandı.", sw.GREEN)
        except tk.TclError:
            _set_status("Panoya kopyalanamadı.", sw.RED)

    def _paste_json() -> None:
        try:
            raw = dlg.clipboard_get()
        except tk.TclError:
            _set_status("Panoda metin bulunamadı.", sw.AMBER)
            return
        label, pal, err = theme_engine.import_theme_json(raw)
        if err or not pal or not label:
            _set_status(err or "Geçersiz tema JSON'u.", sw.RED)
            return
        seeds = theme_engine.extract_seeds(pal)
        derived = theme_engine.derive_palette(seeds)
        state["seeds"] = seeds
        state["preset_overrides"] = {}
        state["overrides"] = {
            k: pal[k]
            for k in _DERIVED_KEYS
            if k in pal and pal[k].lower() != derived[k].lower()
        }
        state["theme_dirty"] = True
        name_var.set(label)
        _refresh_color_widgets()
        _apply_live()
        _set_status("Tema panodan yüklendi: %s" % label, sw.GREEN)

    def _apply_extracted_image(path: str, label_hint: str) -> None:
        seeds, _pal, err = theme_engine.extract_palette_from_image(path)
        if err or not seeds:
            _set_status(err or "Görselden tema çıkarılamadı.", sw.RED)
            return
        state["seeds"] = seeds
        state["preset_overrides"].clear()
        state["overrides"].clear()
        state["theme_dirty"] = True
        name_var.set(label_hint[:24])
        _refresh_color_widgets()
        _apply_live()
        _set_status("Görselden palet çıkarıldı.", sw.GREEN)

    def _from_wallpaper() -> None:
        wp = theme_engine.get_windows_wallpaper_path()
        if not wp:
            _set_status("Masaüstü duvar kağıdı bulunamadı.", sw.AMBER)
            return
        lbl = "Wallpaper" if i18n.get_language() == "en" else "Duvar Kağıdı"
        _apply_extracted_image(wp, lbl)

    def _from_image_file() -> None:
        path = filedialog.askopenfilename(
            parent=dlg,
            title=i18n.tr("Tema çıkarılacak görseli seç"),
            filetypes=[
                ("Images", "*.png;*.jpg;*.jpeg;*.webp;*.bmp"),
                ("All files", "*.*"),
            ],
        )
        if not path:
            return
        import os

        stem = os.path.splitext(os.path.basename(path))[0].replace("_", " ").replace("-", " ").strip()
        lbl = stem.title() or ("Image Theme" if i18n.get_language() == "en" else "Görsel Teması")
        _apply_extracted_image(path, lbl)

    btn_row = tk.Frame(preset_card, bg=sw.RAISED)
    btn_row.pack(fill="x", padx=s(10), pady=(0, s(4)))
    ui_kit.modern_button(
        btn_row,
        text="Tema olarak kaydet",
        bg=sw.BTN,
        fg=sw.FG,
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=_save_as_custom,
    ).pack(side="left", padx=(0, s(4)))
    del_btn = ui_kit.modern_button(
        btn_row,
        text="Sil",
        bg=sw.BTN,
        fg=sw.RED,
        font=ui_kit.ui_font(7),
        padx=s(7),
        pady=s(2),
        command=_delete_custom,
    )
    del_btn.pack(side="left", padx=(0, s(4)))
    ui_kit.modern_button(
        btn_row,
        text="JSON Yapıştır",
        bg=sw.BTN,
        fg=sw.MUTED,
        font=ui_kit.ui_font(7),
        padx=s(7),
        pady=s(2),
        command=_paste_json,
    ).pack(side="right")
    ui_kit.modern_button(
        btn_row,
        text="JSON Kopyala",
        bg=sw.BTN,
        fg=sw.MUTED,
        font=ui_kit.ui_font(7),
        padx=s(7),
        pady=s(2),
        command=_copy_json,
    ).pack(side="right", padx=(0, s(4)))

    extract_row = tk.Frame(preset_card, bg=sw.RAISED)
    extract_row.pack(fill="x", padx=s(10), pady=(0, s(8)))
    tk.Label(
        extract_row,
        text="PALET ÇIKAR",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(side="left", padx=(0, s(6)))
    ui_kit.modern_button(
        extract_row,
        text="Duvar kağıdımdan",
        bg=sw.BTN,
        fg=sw.ACCENT,
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=_from_wallpaper,
    ).pack(side="left", padx=(0, s(4)))
    ui_kit.modern_button(
        extract_row,
        text="Görselden…",
        bg=sw.BTN,
        fg=sw.FG,
        font=ui_kit.ui_font(7),
        padx=s(8),
        pady=s(2),
        command=_from_image_file,
    ).pack(side="left")

    # ── 6 Akıllı Ana Renk (2×3) ──
    seeds_card = ui_kit.modern_card(theme_frame)
    seeds_card.pack(fill="x", pady=(0, s(8)))
    tk.Label(
        seeds_card,
        text="ANA RENKLER (DİĞER 14 TON OTOMATİK TÜRETİLİR)",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(7), s(4)))
    seeds_grid = tk.Frame(seeds_card, bg=sw.RAISED)
    seeds_grid.pack(fill="x", padx=s(10), pady=(0, s(8)))
    for col in range(3):
        seeds_grid.grid_columnconfigure(col, weight=1, uniform="seedcol")

    def _set_color(token_key: str, hex_val: str, is_seed: bool) -> None:
        norm = theme_engine.normalize_hex(hex_val)
        if not norm:
            return
        if is_seed:
            state["seeds"][token_key] = norm
            # Ana tohum değiştiğinde başlangıç şablonunun sabit farklarını bırak;
            # böylece türetilen 14 ton yeni renge anında uyum sağlar.
            state["preset_overrides"].clear()
        else:
            state["overrides"][token_key] = norm
        state["theme_dirty"] = True
        _refresh_color_widgets()
        _apply_live()

    def _pick_color(token_key: str, is_seed: bool) -> None:
        cur = _current_palette().get(token_key, "#4c8dff")
        try:
            _rgb, chosen = colorchooser.askcolor(
                color=cur, parent=dlg, title=token_key
            )
        except tk.TclError:
            return
        if chosen:
            _set_color(token_key, chosen, is_seed)

    def _make_color_cell(
        parent: tk.Widget, token_key: str, label: str, is_seed: bool
    ) -> tk.Frame:
        cell = tk.Frame(parent, bg=sw.RAISED)
        tk.Label(
            cell,
            text=label,
            bg=sw.RAISED,
            fg=sw.MUTED,
            font=ui_kit.ui_font(7),
            anchor="w",
        ).pack(anchor="w")
        inner = tk.Frame(cell, bg=sw.RAISED)
        inner.pack(fill="x", pady=(s(2), 0))
        swatch = tk.Label(
            inner,
            text="",
            width=3,
            bg=_current_palette()[token_key],
            relief="flat",
            highlightthickness=1,
            highlightbackground=sw.ENTRY_BORDER,
            cursor="hand2",
        )
        swatch.pack(side="left", ipady=s(2), padx=(0, s(4)))
        def _on_swatch_click(_ev: Any, k: str = token_key, s_: bool = is_seed) -> None:
            _pick_color(k, s_)

        swatch.bind("<Button-1>", _on_swatch_click)

        var = tk.StringVar(dlg, value=_current_palette()[token_key])
        ent = ui_kit.modern_entry(
            inner,
            textvariable=var,
            bg=sw.CARD,
            fg=sw.FG,
            font=(self.mono, 8),
            width=9,
        )
        ent.pack(side="left", fill="x", expand=True, ipady=s(1))

        def _on_trace(*_args: Any, k: str = token_key, s_: bool = is_seed, v: tk.StringVar = var) -> None:
            if syncing_entries["flag"]:
                return
            norm = theme_engine.normalize_hex(v.get())
            if norm:
                _set_color(k, norm, s_)

        var.trace_add("write", _on_trace)
        if is_seed:
            seed_swatches[token_key] = swatch
            seed_vars[token_key] = var
        else:
            adv_swatches[token_key] = swatch
            adv_vars[token_key] = var
        return cell

    for idx, (skey, slbl) in enumerate(_SEED_LABELS):
        r, c = divmod(idx, 3)
        cell = _make_color_cell(seeds_grid, skey, slbl, is_seed=True)
        cell.grid(
            row=r,
            column=c,
            sticky="ew",
            padx=(0 if c == 0 else s(6), 0),
            pady=(0 if r == 0 else s(6), 0),
        )

    # ── Açılır Gelişmiş (14 türetilmiş token) ──
    adv_bar = tk.Frame(theme_frame, bg=sw.CARD)
    adv_bar.pack(fill="x", pady=(0, s(4)))
    adv_card = ui_kit.modern_card(theme_frame)
    adv_grid = tk.Frame(adv_card, bg=sw.RAISED)
    adv_grid.pack(fill="x", padx=s(10), pady=s(8))
    for col in range(3):
        adv_grid.grid_columnconfigure(col, weight=1, uniform="advcol")

    for idx, dkey in enumerate(_DERIVED_KEYS):
        r, c = divmod(idx, 3)
        cell = _make_color_cell(adv_grid, dkey, dkey, is_seed=False)
        cell.grid(
            row=r,
            column=c,
            sticky="ew",
            padx=(0 if c == 0 else s(6), 0),
            pady=(0 if r == 0 else s(4), 0),
        )

    def _toggle_adv() -> None:
        state["advanced_open"] = not state["advanced_open"]
        if state["advanced_open"]:
            adv_toggle_btn.config(text=i18n.tr("▾ Gelişmiş (tüm 20 token)"))
            adv_card.pack(fill="x", pady=(0, s(8)))
        else:
            adv_toggle_btn.config(text=i18n.tr("▸ Gelişmiş (tüm 20 token)"))
            adv_card.pack_forget()
        _fit_dialog(reposition=False)

    def _reset_overrides() -> None:
        state["preset_overrides"].clear()
        state["overrides"].clear()
        state["theme_dirty"] = True
        _refresh_color_widgets()
        _apply_live()
        _set_status("Türetilmiş 14 token otomatiğe sıfırlandı.", sw.MUTED)

    adv_toggle_btn = ui_kit.modern_button(
        adv_bar,
        text="▸ Gelişmiş (tüm 20 token)",
        bg=sw.BTN,
        fg=sw.MUTED,
        font=ui_kit.ui_font(7, "bold"),
        padx=s(8),
        pady=s(2),
        command=_toggle_adv,
    )
    adv_toggle_btn.pack(side="left")
    ui_kit.modern_button(
        adv_bar,
        text="Otomatiğe dön",
        bg=sw.BTN,
        fg=sw.DIM,
        font=ui_kit.ui_font(7),
        padx=s(7),
        pady=s(2),
        command=_reset_overrides,
    ).pack(side="right")

    # =========================================================================
    # SEKME 2: DÜZEN & TİPOGRAFİ STÜDYOSU
    # =========================================================================
    # 1. Hazır Şablonlar
    lp_card = ui_kit.modern_card(layout_frame)
    lp_card.pack(fill="x", pady=(0, s(8)))
    lp_row = tk.Frame(lp_card, bg=sw.RAISED)
    lp_row.pack(fill="x", padx=s(10), pady=s(8))
    tk.Label(
        lp_row,
        text="HAZIR DÜZENLER",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(side="left")

    toggle_vars: dict[str, tk.BooleanVar] = {}
    toggle_cbs: dict[str, tk.Checkbutton] = {}
    width_var = tk.IntVar(dlg, value=int(state["layout"]["card_width"]))
    radius_var = tk.IntVar(dlg, value=int(state["layout"]["corner_radius"]))
    badge_btns: dict[str, tk.Button] = {}
    dens_btns: dict[str, tk.Button] = {}
    tab_strip_btns: dict[str, tk.Button] = {}
    ui_font_var = tk.StringVar(dlg)
    mono_font_var = tk.StringVar(dlg)

    def _sync_vol_toggle_state() -> None:
        vol_cb = toggle_cbs.get("show_spark_volume")
        if vol_cb is not None:
            try:
                vol_cb.config(
                    state="normal" if state["layout"].get("show_sparkline", True) else "disabled"
                )
            except tk.TclError:
                pass

    def _sync_layout_widgets() -> None:
        lay = state["layout"]
        for k, v in toggle_vars.items():
            v.set(bool(lay[k]))
        _sync_vol_toggle_state()
        width_var.set(int(lay["card_width"]))
        width_val_lbl.config(text="%d px" % int(lay["card_width"]))
        radius_var.set(int(lay["corner_radius"]))
        radius_val_lbl.config(text="%d px" % int(lay["corner_radius"]))
        for bk, btn in badge_btns.items():
            act = lay["badge_style"] == bk
            btn.config(
                bg=sw.ACCENT if act else sw.BTN,
                fg=ui_kit.contrast_fg(sw.ACCENT) if act else sw.MUTED,
            )
        for dk, btn in dens_btns.items():
            act = lay["density"] == dk
            btn.config(
                bg=sw.ACCENT if act else sw.BTN,
                fg=ui_kit.contrast_fg(sw.ACCENT) if act else sw.MUTED,
            )
        for tsk, btn in tab_strip_btns.items():
            act = lay.get("tab_strip_mode", "auto") == tsk
            btn.config(
                bg=sw.ACCENT if act else sw.BTN,
                fg=ui_kit.contrast_fg(sw.ACCENT) if act else sw.MUTED,
            )
        ui_font_var.set(lay["ui_font_family"] or i18n.tr("Varsayılan"))
        mono_font_var.set(lay["mono_font_family"] or i18n.tr("Otomatik"))

    def _apply_layout_preset(preset_key: str) -> None:
        preset = theme_engine.LAYOUT_PRESETS.get(preset_key)
        if not preset:
            return
        state["layout"].update(preset)
        _sync_layout_widgets()
        _apply_live()
        _set_status("Düzen şablonu uygulandı.", sw.GREEN)

    for pkey, plbl in (
        ("trader", "Trader"),
        ("minimal", "Minimal"),
        ("classic", "Klasik"),
    ):
        ui_kit.modern_button(
            lp_row,
            text=plbl,
            bg=sw.BTN,
            fg=sw.FG,
            font=ui_kit.ui_font(7, "bold"),
            padx=s(9),
            pady=s(2),
            command=partial(_apply_layout_preset, pkey),
        ).pack(side="right", padx=(s(4), 0))

    # 2. Satır Öğeleri (2×3)
    vis_card = ui_kit.modern_card(layout_frame)
    vis_card.pack(fill="x", pady=(0, s(8)))
    tk.Label(
        vis_card,
        text="SATIR ÖĞELERİ",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(7), s(3)))
    vis_grid = tk.Frame(vis_card, bg=sw.RAISED)
    vis_grid.pack(fill="x", padx=s(10), pady=(0, s(8)))
    for col in range(2):
        vis_grid.grid_columnconfigure(col, weight=1, uniform="viscol")

    def _on_toggle(key: str) -> None:
        state["layout"][key] = bool(toggle_vars[key].get())
        if key == "show_sparkline":
            _sync_vol_toggle_state()
        _apply_live()

    for idx, (tkey, tlbl) in enumerate(_LAYOUT_TOGGLES):
        var = tk.BooleanVar(dlg, value=bool(state["layout"][tkey]))
        toggle_vars[tkey] = var
        r, c = divmod(idx, 2)
        cb = ui_kit.modern_checkbutton(
            vis_grid,
            text=tlbl,
            variable=var,
            bg=sw.RAISED,
            fg=sw.FG,
            activebackground=sw.RAISED,
            activeforeground=sw.FG,
            selectcolor=sw.CARD,
            font=ui_kit.ui_font(8),
            command=partial(_on_toggle, tkey),
        )
        cb.grid(row=r, column=c, sticky="w", pady=s(2))
        toggle_cbs[tkey] = cb

    # 3. Kart Boyutu & Stil
    geo_card = ui_kit.modern_card(layout_frame)
    geo_card.pack(fill="x", pady=(0, s(8)))
    tk.Label(
        geo_card,
        text="BOYUT VE STİL",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(7), s(3)))

    # Genişlik
    w_row = tk.Frame(geo_card, bg=sw.RAISED)
    w_row.pack(fill="x", padx=s(10), pady=s(3))
    tk.Label(
        w_row, text="Kart genişliği", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")
    width_val_lbl = tk.Label(
        w_row,
        text="%d px" % width_var.get(),
        bg=sw.RAISED,
        fg=sw.ACCENT,
        font=(self.mono, 8, "bold"),
        width=6,
        anchor="e",
    )
    width_val_lbl.pack(side="right")

    def _on_width(val: str) -> None:
        iv = int(round(float(val)))
        state["layout"]["card_width"] = iv
        width_val_lbl.config(text="%d px" % iv)
        _apply_live()

    tk.Scale(
        w_row,
        from_=240,
        to=380,
        resolution=4,
        orient="horizontal",
        variable=width_var,
        showvalue=False,
        bg=sw.RAISED,
        fg=sw.FG,
        troughcolor=sw.TRACK,
        activebackground=sw.ACCENT,
        highlightthickness=0,
        bd=0,
        length=s(150),
        command=_on_width,
    ).pack(side="right", padx=(0, s(8)))

    # Köşe yuvarlaklığı
    r_row = tk.Frame(geo_card, bg=sw.RAISED)
    r_row.pack(fill="x", padx=s(10), pady=s(3))
    tk.Label(
        r_row, text="Köşe yuvarlaklığı", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")
    radius_val_lbl = tk.Label(
        r_row,
        text="%d px" % radius_var.get(),
        bg=sw.RAISED,
        fg=sw.ACCENT,
        font=(self.mono, 8, "bold"),
        width=6,
        anchor="e",
    )
    radius_val_lbl.pack(side="right")

    def _on_radius(val: str) -> None:
        iv = int(round(float(val)))
        state["layout"]["corner_radius"] = iv
        radius_val_lbl.config(text="%d px" % iv)
        _apply_live()

    tk.Scale(
        r_row,
        from_=0,
        to=18,
        resolution=1,
        orient="horizontal",
        variable=radius_var,
        showvalue=False,
        bg=sw.RAISED,
        fg=sw.FG,
        troughcolor=sw.TRACK,
        activebackground=sw.ACCENT,
        highlightthickness=0,
        bd=0,
        length=s(150),
        command=_on_radius,
    ).pack(side="right", padx=(0, s(8)))

    # Rozet stili
    b_row = tk.Frame(geo_card, bg=sw.RAISED)
    b_row.pack(fill="x", padx=s(10), pady=s(4))
    tk.Label(
        b_row, text="Değişim rozeti", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")

    def _pick_badge(style_key: str) -> None:
        state["layout"]["badge_style"] = style_key
        _sync_layout_widgets()
        _apply_live()

    for bk, blbl in (("minimal", "Sade"), ("square", "Köşeli"), ("pill", "Hap")):
        btn = ui_kit.modern_button(
            b_row,
            text=blbl,
            bg=sw.BTN,
            fg=sw.MUTED,
            font=ui_kit.ui_font(7, "bold"),
            padx=s(8),
            pady=s(2),
            command=partial(_pick_badge, bk),
        )
        btn.pack(side="right", padx=(s(4), 0))
        badge_btns[bk] = btn

    # Yoğunluk
    d_row = tk.Frame(geo_card, bg=sw.RAISED)
    d_row.pack(fill="x", padx=s(10), pady=s(4))
    tk.Label(
        d_row, text="Yoğunluk", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")

    def _pick_density(dkey: str) -> None:
        state["layout"]["density"] = dkey
        _sync_layout_widgets()
        _apply_live()

    for dk, dlbl in (("compact", "Kompakt"), ("normal", "Normal")):
        btn = ui_kit.modern_button(
            d_row,
            text=dlbl,
            bg=sw.BTN,
            fg=sw.MUTED,
            font=ui_kit.ui_font(7, "bold"),
            padx=s(8),
            pady=s(2),
            command=partial(_pick_density, dk),
        )
        btn.pack(side="right", padx=(s(4), 0))
        dens_btns[dk] = btn

    # Sekme şeridi
    ts_row = tk.Frame(geo_card, bg=sw.RAISED)
    ts_row.pack(fill="x", padx=s(10), pady=(s(2), s(8)))
    tk.Label(
        ts_row, text="Sekme şeridi", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")

    def _pick_tab_strip(mode_key: str) -> None:
        state["layout"]["tab_strip_mode"] = mode_key
        _sync_layout_widgets()
        _apply_live()

    for tsk, tslbl in (
        ("off", "Kapalı"),
        ("groups", "Gruplar"),
        ("watchlists", "Listeler"),
        ("auto", "Oto"),
    ):
        btn = ui_kit.modern_button(
            ts_row,
            text=tslbl,
            bg=sw.BTN,
            fg=sw.MUTED,
            font=ui_kit.ui_font(7, "bold"),
            padx=s(7),
            pady=s(2),
            command=partial(_pick_tab_strip, tsk),
        )
        btn.pack(side="right", padx=(s(4), 0))
        tab_strip_btns[tsk] = btn

    # 4. Tipografi
    typo_card = ui_kit.modern_card(layout_frame)
    typo_card.pack(fill="x", pady=(0, s(8)))
    tk.Label(
        typo_card,
        text="TİPOGRAFİ",
        bg=sw.RAISED,
        fg=sw.DIM,
        font=ui_kit.ui_font(6, "bold"),
        anchor="w",
    ).pack(fill="x", padx=s(10), pady=(s(7), s(3)))

    default_ui_lbl = i18n.tr("Varsayılan")
    default_mono_lbl = i18n.tr("Otomatik")
    ui_fonts = [default_ui_lbl, *_installed_fonts(dlg, theme_engine.CURATED_UI_FONTS)]
    mono_fonts = [default_mono_lbl, *_installed_fonts(dlg, theme_engine.CURATED_MONO_FONTS)]

    f1 = tk.Frame(typo_card, bg=sw.RAISED)
    f1.pack(fill="x", padx=s(10), pady=s(3))
    tk.Label(
        f1, text="Arayüz fontu", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")
    ui_cb = ttk.Combobox(
        f1,
        textvariable=ui_font_var,
        values=ui_fonts,
        state="readonly",
        width=20,
        font=ui_kit.ui_font(8),
    )
    ui_cb.pack(side="right")

    f2 = tk.Frame(typo_card, bg=sw.RAISED)
    f2.pack(fill="x", padx=s(10), pady=(s(3), s(8)))
    tk.Label(
        f2, text="Fiyat fontu (mono)", bg=sw.RAISED, fg=sw.FG, font=ui_kit.ui_font(8)
    ).pack(side="left")
    mono_cb = ttk.Combobox(
        f2,
        textvariable=mono_font_var,
        values=mono_fonts,
        state="readonly",
        width=20,
        font=ui_kit.ui_font(8),
    )
    mono_cb.pack(side="right")

    def _on_ui_font(_ev: Any = None) -> None:
        val = ui_font_var.get()
        state["layout"]["ui_font_family"] = "" if val == default_ui_lbl else val
        _apply_live()

    def _on_mono_font(_ev: Any = None) -> None:
        val = mono_font_var.get()
        state["layout"]["mono_font_family"] = "" if val == default_mono_lbl else val
        _apply_live()

    ui_cb.bind("<<ComboboxSelected>>", _on_ui_font)
    mono_cb.bind("<<ComboboxSelected>>", _on_mono_font)

    # =========================================================================
    # ALT ÇUBUK (Durum + İptal + Uygula ve Kaydet)
    # =========================================================================
    tk.Frame(dlg, bg=sw.DIVIDER, height=1).pack(fill="x", padx=s(16), pady=(s(4), 0))
    foot = tk.Frame(dlg, bg=sw.CARD)
    foot.pack(fill="x", padx=s(16), pady=(s(8), s(12)))
    status_lbl = tk.Label(
        foot,
        textvariable=status_var,
        bg=sw.CARD,
        fg=sw.DIM,
        font=self.f_foot,
        anchor="w",
    )
    status_lbl.pack(side="left", fill="x", expand=True)

    def _commit_and_close() -> None:
        if state["theme_dirty"]:
            _save_as_custom()
            if state["theme_dirty"]:
                return
        committed["saved"] = True
        self.apply_studio_state(
            theme_key=state["active_key"],
            custom_themes=state["custom_themes"],
            layout_updates=state["layout"],
            palette_override=None,
            persist=True,
        )
        try:
            dlg.destroy()
        except tk.TclError:
            pass

    ui_kit.modern_button(
        foot,
        text="Uygula ve Kaydet",
        bg=sw.ACCENT,
        fg=ui_kit.contrast_fg(sw.ACCENT),
        font=ui_kit.ui_font(8, "bold"),
        padx=s(14),
        pady=s(4),
        command=_commit_and_close,
    ).pack(side="right")
    ui_kit.modern_button(
        foot,
        text="İptal",
        bg=sw.BTN,
        fg=sw.MUTED,
        font=ui_kit.ui_font(8),
        padx=s(10),
        pady=s(4),
        command=_revert_and_close,
    ).pack(side="right", padx=(0, s(6)))

    def _fit_dialog(reposition: bool = True) -> None:
        if not dlg.winfo_exists():
            return
        dlg.update_idletasks()
        sm = ctypes.windll.user32.GetSystemMetrics
        scr_w, scr_h = sm(0), sm(1)
        w = min(max(s(490), dlg.winfo_reqwidth()), scr_w - s(32))
        h = min(dlg.winfo_reqheight(), scr_h - s(64))
        if reposition:
            wx = self.root.winfo_rootx()
            wy = self.root.winfo_rooty()
            ww = self.root.winfo_width()
            # Gerçek widget'ın yanına yerleştir ki canlı önizleme kapanmasın
            if wx + ww + s(14) + w <= scr_w - s(8):
                x = wx + ww + s(14)
            elif wx - s(14) - w >= s(8):
                x = wx - s(14) - w
            else:
                x = max(s(8), scr_w // 2 - w // 2)
            y = max(s(12), min(wy, scr_h - h - s(48)))
        else:
            x, y = dlg.winfo_x(), dlg.winfo_y()
        dlg.geometry("%dx%d+%d+%d" % (w, h, x, y))

    _rebuild_source_combo()
    _refresh_color_widgets()
    _sync_layout_widgets()
    _sync_tabs()
    _fit_dialog(reposition=True)

    # Test kancaları
    dlg._studio_state = state  # type: ignore[attr-defined]
    dlg._studio_apply = _commit_and_close  # type: ignore[attr-defined]
    dlg._studio_cancel = _revert_and_close  # type: ignore[attr-defined]
    dlg._studio_set_color = _set_color  # type: ignore[attr-defined]
    dlg._studio_save_custom = _save_as_custom  # type: ignore[attr-defined]
    dlg._studio_apply_preset = _apply_layout_preset  # type: ignore[attr-defined]
    dlg._studio_switch_tab = _switch_tab  # type: ignore[attr-defined]
    dlg._studio_extract_image = _apply_extracted_image  # type: ignore[attr-defined]
    return dlg
