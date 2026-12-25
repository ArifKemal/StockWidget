"""README/tanıtım için 6 adımlı İngilizce demo GIF'i gerçek uygulamadan kaydeder.

`tools/screenshot.py` ile aynı çevrimdışı sahte veri düzeneğini kullanır
(ağa çıkmaz). Deterministik koreografi + kare başına özel süre (variable
frame duration) ile akıcı, bulanıksız ve kırpılmasız bir GIF üretir:
  1. Kompakt kart + Ctrl+K komut paleti (`nvda` → Enter)
  2. NVDA detay paneli (`1D` VWAP + teknik şerit + EN haberler → `1M` → `1Y` →
     mum modu + 9 adımlı pürüzsüz crosshair & yüzen tarih rozeti taraması)
  3. Portföy & 4x AA performans grafiği (30 günlük geçmiş + maliyet çizgisi)
  4. Portföy Dağılımı (4x supersampled PIL Donut grafiği)
  5. SEC EDGAR 5-Second X-Ray (nakit/borç, runway, 4Ç trend, son bildirimler)
  6. Ayarlar (2 sütunlu Görünüm / Veri / Davranış paneli)
  7. Hızlı tüm temalar finali (Slate → Graphite → Light → High Contrast →
     Neon → Cyber → Synth → Blade → Night) ve başa kusursuz döngü

Kullanım:  python tools/record_demo.py
Çıktı:     docs/demo.gif
"""
import os
import shutil
import sys
import time

import numpy as np
from PIL import Image, ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, ROOT)

import tools.screenshot as shot  # noqa: E402

OUT = os.path.join(ROOT, "docs", "demo.gif")
DATA_DIR = shot.DATA_DIR
BACKDROP = "#e4e8ee"

PAD = 20
WIDGET_X, WIDGET_Y = 60, 60


def find_entry(widget):
    """Palet diyalogu içindeki ilk Entry'yi bul."""
    import tkinter as tk
    if isinstance(widget, tk.Entry):
        return widget
    for child in widget.winfo_children():
        found = find_entry(child)
        if found is not None:
            return found
    return None


def pump(root, seconds=0.05, steps=3):
    """Tk olay döngüsünü kısa süre çalıştırarak çizim/thread sonuçlarını uygula."""
    dt = seconds / max(1, steps)
    for _ in range(max(1, steps)):
        root.update_idletasks()
        root.update()
        time.sleep(dt)


def wait_until(root, predicate, timeout=3.5):
    """Koşul sağlanana kadar Tk döngüsünü pompalar."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        root.update_idletasks()
        root.update()
        if predicate():
            return True
        time.sleep(0.025)
    return False


def compact_scrollable_dialog(dlg, max_canvas_h=132, min_canvas_h=180):
    """Demo çerçevesi aşırı uzamasın diye uzun kaydırılabilir canvas'ı kompaktlar."""
    import tkinter as tk
    canvases = []

    def walk(w):
        for ch in w.winfo_children():
            if isinstance(ch, tk.Canvas):
                canvases.append(ch)
            walk(ch)

    walk(dlg)
    for c in canvases:
        try:
            h = int(float(c.cget("height")))
        except (ValueError, tk.TclError):
            continue
        if h >= min_canvas_h and h > max_canvas_h:
            c.configure(height=max_canvas_h)
    dlg.update_idletasks()
    w = max(dlg.winfo_width(), dlg.winfo_reqwidth())
    h = dlg.winfo_reqheight()
    dlg.geometry("%dx%d" % (w, h))


def place_centered(dlg, cx, cy, min_x, min_y, max_x, max_y):
    """Diyalogu belirtilen alan içinde taşmadan ortalar."""
    dlg.update_idletasks()
    w = max(dlg.winfo_width(), dlg.winfo_reqwidth())
    h = max(dlg.winfo_height(), dlg.winfo_reqheight())
    # Windows pencere başlık çubuğu + dış çerçeve payı
    frame_h = max(32, dlg.winfo_rooty() - dlg.winfo_y())
    total_h = h + frame_h + 10
    x = max(min_x, min(int(cx - w // 2), max_x - w))
    y = max(min_y, min(int(cy - total_h // 2), max_y - total_h))
    dlg.geometry("+%d+%d" % (x, y))
    return w, total_h


def main():
    os.environ["SW_DISABLE_TRAY"] = "1"
    os.environ["SW_SCALE"] = "1.0"
    os.environ.pop("SW_SMOKE", None)
    shot.write_config(language="en", chart_vwap=True)
    os.environ["SW_DATA_DIR"] = DATA_DIR

    import tkinter as tk
    import sec_xray
    import stock_widget as sw

    sw.fetch_quote = shot.make_quote
    sw.fetch_series = shot.make_series
    sw.fetch_news = shot.make_news
    sec_xray.fetch_sec_xray = shot.make_sec_xray
    sw.hotkey_loop = lambda events, stop_flag: events.put("registered")

    app = sw.StockWidget()
    app.check_updates = lambda silent=False: None
    app.history = shot.make_portfolio_history(30)
    pump(app.root, 0.15, 5)
    app.apply_data({s: shot.make_quote(s) for s in shot.SYMBOLS}, False)
    app.cfg["x"] = WIDGET_X
    app.cfg["y"] = WIDGET_Y
    app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
    pump(app.root, 0.15, 5)

    # ── Ön ölçüm: widget + detay paneli + en uzun diyalog yüksekliği ──
    app.open_detail("NVDA")
    wait_until(
        app.root,
        lambda: (
            getattr(app, "_detail", None) is not None
            and not app._detail.news_loading
            and bool(app._detail.news_items)
        ),
        timeout=3.0,
    )
    panel0 = app._detail
    assert panel0 is not None
    try:
        panel0.win.attributes("-alpha", 1.0)
    except tk.TclError:
        pass
    pump(app.root, 0.10, 3)

    wx, wy = app.root.winfo_rootx(), app.root.winfo_rooty()
    ww, wh = app.root.winfo_width(), app.root.winfo_height()
    px, py = panel0.win.winfo_rootx(), panel0.win.winfo_rooty()
    pw, ph = panel0.win.winfo_width(), panel0.win.winfo_height()

    # Modallerin gerçek dış yüksekliğini ölç (hiçbiri alt kenardan kırpılmasın)
    max_modal_h = ph
    for kind, opener in (
        ("pf", lambda: app.open_portfolio_editor()),
        ("alloc", lambda: app.open_portfolio_allocation()),
        ("xray", lambda: app.open_sec_xray("NVDA", parent=panel0.win)),
        ("settings", lambda: app.open_settings_editor()),
    ):
        d = opener()
        if d is None:
            continue
        if kind == "pf":
            compact_scrollable_dialog(d, max_canvas_h=132, min_canvas_h=140)
        elif kind == "settings":
            compact_scrollable_dialog(d, max_canvas_h=440, min_canvas_h=200)
        elif kind == "xray" and hasattr(d, "_xray_fill"):
            d._xray_fill(shot.make_sec_xray("NVDA"))
        pump(app.root, 0.15, 4)
        if d.winfo_exists():
            title_h = max(32, d.winfo_rooty() - d.winfo_y())
            outer_h = d.winfo_height() + title_h + 12
            if outer_h > max_modal_h:
                max_modal_h = outer_h
            d.destroy()
            pump(app.root, 0.08, 2)

    panel0.close()
    wait_until(app.root, lambda: getattr(app, "_detail", None) is None, timeout=2.0)
    pump(app.root, 0.12, 4)

    union_x1 = min(wx, px)
    union_y1 = min(wy, py)
    union_x2 = max(wx + ww, px + pw)
    union_y2 = max(wy + wh, py + ph, union_y1 + max_modal_h)

    cap_x1 = union_x1 - PAD
    cap_y1 = union_y1 - PAD
    cap_x2 = union_x2 + PAD
    cap_y2 = union_y2 + PAD
    cap_w = cap_x2 - cap_x1
    cap_h = cap_y2 - cap_y1

    backdrop = tk.Toplevel(app.root)
    backdrop.overrideredirect(True)
    backdrop.configure(bg=BACKDROP)
    backdrop.geometry("%dx%d+%d+%d" % (cap_w, cap_h, cap_x1, cap_y1))
    backdrop.attributes("-topmost", False)
    backdrop.lower(app.root)
    app.root.lift()
    pump(app.root, 0.15, 5)

    captured: list[tuple[Image.Image, int, str]] = []

    def snap(duration_ms: int, top_windows=(), bg_color: str = BACKDROP):
        backdrop.configure(bg=bg_color)
        backdrop.lower(app.root)
        app.root.lift()
        for win in top_windows:
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.lift()
                except tk.TclError:
                    pass
        pump(app.root, 0.06, 2)
        img = ImageGrab.grab(bbox=(cap_x1, cap_y1, cap_x2, cap_y2)).convert("RGB")
        captured.append((img, int(duration_ms), bg_color))

    # ── 1. Compact watchlist card + Ctrl+K Command Palette ──
    snap(520)

    app.toggle_command_palette()
    pump(app.root, 0.12, 4)
    dlg = getattr(app, "_palette_dlg", None)
    snap(220, (dlg,))

    entry = find_entry(dlg) if dlg is not None else None
    for ch in ("n", "v", "d", "a"):
        if entry is not None:
            entry.insert("end", ch)
            entry.event_generate("<KeyRelease>")
        pump(app.root, 0.06, 2)
        snap(85, (dlg,))
    snap(280, (dlg,))

    if entry is not None:
        entry.event_generate("<KeyPress>", keysym="Return")
    wait_until(
        app.root,
        lambda: getattr(app, "_detail", None) is not None,
        timeout=1.5,
    )
    if getattr(app, "_detail", None) is None:
        app.open_detail("NVDA")

    wait_until(
        app.root,
        lambda: (
            getattr(app, "_detail", None) is not None
            and not app._detail.news_loading
            and bool(app._detail.news_items)
        ),
        timeout=3.0,
    )
    panel = app._detail
    assert panel is not None
    try:
        panel.win.attributes("-alpha", 1.0)
    except tk.TclError:
        pass
    pump(app.root, 0.25, 6)

    # ── 2. Detail panel: 1D VWAP → 1M → 1Y → Candlesticks + Crosshair sweep ──
    snap(950, (panel.win,))

    panel.set_tf("1A")
    wait_until(
        app.root,
        lambda: "1A" in panel.series and panel.loading is None,
        timeout=3.0,
    )
    pump(app.root, 0.24, 6)
    snap(500, (panel.win,))

    panel.set_tf("1Y")
    wait_until(
        app.root,
        lambda: "1Y" in panel.series and panel.loading is None,
        timeout=3.0,
    )
    pump(app.root, 0.24, 6)
    snap(440, (panel.win,))

    panel.toggle_mode()
    pump(app.root, 0.14, 4)
    snap(420, (panel.win,))

    plot = panel._plot
    if plot and plot.get("n", 0) > 4:
        n_pts = plot["n"]
        steps_n = 14
        fracs = [0.14 + (0.70 * i / float(steps_n - 1)) for i in range(steps_n)]
        for i, frac in enumerate(fracs):
            idx = max(0, min(n_pts - 1, int(round(frac * (n_pts - 1)))))
            panel._hover_idx = idx
            panel._draw_hover(idx)
            pump(app.root, 0.04, 2)
            dur = 300 if i == len(fracs) - 1 else 70
            snap(dur, (panel.win,))
        panel._clear_hover()
        pump(app.root, 0.08, 2)

    # Modal pencereleri sağ/orta alanda temiz konumlandır
    modal_cx = px + pw // 2
    modal_cy = (union_y1 + union_y2) // 2

    # ── 3. Portfolio & 4x AA Performance Chart ──
    pf_dlg = app.open_portfolio_editor()
    pump(app.root, 0.16, 4)
    if pf_dlg is not None and pf_dlg.winfo_exists():
        compact_scrollable_dialog(pf_dlg, max_canvas_h=132, min_canvas_h=140)
        place_centered(
            pf_dlg, modal_cx, modal_cy,
            union_x1 + 10, union_y1 + 4, union_x2 - 10, union_y2 - 4,
        )
        pump(app.root, 0.16, 4)
        snap(1150, (panel.win, pf_dlg))
        pf_dlg.destroy()
        pump(app.root, 0.08, 2)

    # ── 4. Allocation Donut (4x supersampled PIL) ──
    alloc_dlg = app.open_portfolio_allocation()
    pump(app.root, 0.18, 4)
    if alloc_dlg is not None and alloc_dlg.winfo_exists():
        place_centered(
            alloc_dlg, modal_cx, modal_cy,
            union_x1 + 10, union_y1 + 4, union_x2 - 10, union_y2 - 4,
        )
        pump(app.root, 0.16, 4)
        snap(1050, (panel.win, alloc_dlg))
        alloc_dlg.destroy()
        pump(app.root, 0.08, 2)

    # ── 5. SEC EDGAR 5-Second X-Ray (NVDA) ──
    xray_dlg = app.open_sec_xray("NVDA", parent=panel.win)
    pump(app.root, 0.12, 3)
    if xray_dlg.winfo_exists():
        if hasattr(xray_dlg, "_xray_fill"):
            xray_dlg._xray_fill(shot.make_sec_xray("NVDA"))
        pump(app.root, 0.14, 4)
        place_centered(
            xray_dlg, modal_cx, modal_cy,
            union_x1 + 10, union_y1 + 4, union_x2 - 10, union_y2 - 4,
        )
        pump(app.root, 0.16, 4)
        snap(1250, (panel.win, xray_dlg))
        xray_dlg.destroy()
        pump(app.root, 0.08, 2)

    # ── 6. Settings (2-column Appearance / Data / Behavior panel) ──
    set_dlg = app.open_settings_editor()
    pump(app.root, 0.16, 4)
    if set_dlg is not None and set_dlg.winfo_exists():
        compact_scrollable_dialog(set_dlg, max_canvas_h=440, min_canvas_h=200)
        place_centered(
            set_dlg, modal_cx, modal_cy,
            union_x1 + 10, union_y1 + 4, union_x2 - 10, union_y2 - 4,
        )
        pump(app.root, 0.16, 4)
        snap(1150, (panel.win, set_dlg))
        set_dlg.destroy()
        pump(app.root, 0.08, 2)

    # ── 7. Rapid all-themes finale → Night → seamless loop ──
    panel.toggle_mode()
    pump(app.root, 0.12, 3)
    theme_tour = (
        ("slate", 250, BACKDROP),
        ("grafit", 250, BACKDROP),
        ("acik", 300, "#2a303c"),
        ("kontrast", 260, BACKDROP),
        ("neon", 280, BACKDROP),
        ("siber", 270, BACKDROP),
        ("synth", 270, BACKDROP),
        ("blade", 320, BACKDROP),
    )
    for t_key, t_ms, t_bg in theme_tour:
        app.set_theme(t_key)
        app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
        pump(app.root, 0.20, 4)
        snap(t_ms, (panel.win,), bg_color=t_bg)

    app.set_theme("gece")
    app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
    pump(app.root, 0.20, 4)
    snap(340, (panel.win,))

    panel.close()
    wait_until(app.root, lambda: getattr(app, "_detail", None) is None, timeout=2.0)
    pump(app.root, 0.14, 4)
    snap(280)

    # Clean up Tk
    try:
        backdrop.destroy()
    except tk.TclError:
        pass
    try:
        app.stop_flag.set()
        app.wake.set()
        app.root.quit()
        app.root.destroy()
    except Exception:
        pass

    # Assemble transparent GIF with exact union crop
    crop = (
        union_x1 - cap_x1 - 1,
        union_y1 - cap_y1 - 1,
        union_x2 - cap_x1 + 1,
        union_y2 - cap_y1 + 1,
    )
    paletted = []
    durations = []
    for frame, dur, bg_color in captured:
        cropped = frame.crop(crop)
        rgba = shot.key_out_backdrop(cropped, color=bg_color)
        alpha = np.array(rgba.getchannel("A"))
        q = rgba.convert("RGB").quantize(
            colors=254,
            method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.NONE,
        )
        arr = np.array(q).copy()
        arr[alpha < 128] = 254
        out_img = Image.fromarray(arr, mode="P")
        pal = q.getpalette() or []
        pal += [0] * (768 - len(pal))
        out_img.putpalette(pal)
        out_img.info["transparency"] = 254
        paletted.append(out_img)
        durations.append(dur)

    paletted[0].save(
        OUT,
        save_all=True,
        append_images=paletted[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
        transparency=254,
    )
    total_s = sum(durations) / 1000.0
    print(
        "yazıldı: docs/demo.gif (%d kare, %dx%d, %.1fs, %.1f KB)"
        % (
            len(paletted),
            paletted[0].width,
            paletted[0].height,
            total_s,
            os.path.getsize(OUT) / 1024.0,
        )
    )
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    return 0 if os.path.exists(OUT) else 1


if __name__ == "__main__":
    sys.exit(main())
