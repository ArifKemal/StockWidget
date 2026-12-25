"""README/tanıtım için İngilizce demo GIF'i gerçek uygulamadan kaydeder.

`tools/screenshot.py` ile aynı çevrimdışı sahte veri düzeneğini kullanır
(ağa çıkmaz). Deterministik koreografi + kare başına özel süre (variable
frame duration) ile akıcı, bulanıksız ve yarı saydam kare içermeyen bir
GIF üretir:
  1. Kompakt kart (WATCHLIST, 4x AA sparkline + hacim, POST rozetleri, portföy)
  2. Ctrl+K komut paleti (`n`, `v`, `d`, `a` → Enter)
  3. NVDA detay paneli (1D + VWAP + hedef/maliyet + teknik şerit + EN haberler)
  4. 1M → 1Y sekmeleri + mum (candles) modu
  5. 4x AA mum grafiği üzerinde akıcı crosshair + yüzen tarih rozeti taraması
  6. Canlı tema geçişi (Night → Neon cyberpunk → Night)
  7. Temiz kapanış (döngü başa kusursuz bağlanır)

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
WIDGET_X, WIDGET_Y = 60, 80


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


def wait_until(root, predicate, timeout=3.0):
    """Koşul sağlanana kadar Tk döngüsünü pompalar."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        root.update_idletasks()
        root.update()
        if predicate():
            return True
        time.sleep(0.025)
    return False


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
    pump(app.root, 0.15, 5)
    app.apply_data({s: shot.make_quote(s) for s in shot.SYMBOLS}, False)
    app.cfg["x"] = WIDGET_X
    app.cfg["y"] = WIDGET_Y
    app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
    pump(app.root, 0.15, 5)

    # Önce bir kez detay panelini açıp gerçek union bounding box'ını ölç,
    # sonra kapatıp temiz senaryoya başla — böylece kırpma her zaman piksel hassas.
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
    assert panel0 is not None, "detail panel could not open"
    try:
        panel0.win.attributes("-alpha", 1.0)
    except tk.TclError:
        pass
    pump(app.root, 0.12, 4)

    wx, wy = app.root.winfo_rootx(), app.root.winfo_rooty()
    ww, wh = app.root.winfo_width(), app.root.winfo_height()
    px, py = panel0.win.winfo_rootx(), panel0.win.winfo_rooty()
    pw, ph = panel0.win.winfo_width(), panel0.win.winfo_height()

    union_x1 = min(wx, px)
    union_y1 = min(wy, py)
    union_x2 = max(wx + ww, px + pw)
    union_y2 = max(wy + wh, py + ph)

    panel0.close()
    wait_until(app.root, lambda: getattr(app, "_detail", None) is None, timeout=2.0)
    pump(app.root, 0.12, 4)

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

    captured: list[tuple[Image.Image, int]] = []

    def snap(duration_ms: int, top_windows=()):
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
        captured.append((img, int(duration_ms)))

    # 1. Compact watchlist card
    snap(850)

    # 2. Command Palette (Ctrl+K) + crisp typing
    app.toggle_command_palette()
    pump(app.root, 0.12, 4)
    dlg = getattr(app, "_palette_dlg", None)
    snap(350, (dlg,))

    entry = find_entry(dlg) if dlg is not None else None
    for ch in ("n", "v", "d", "a"):
        if entry is not None:
            entry.insert("end", ch)
            entry.event_generate("<KeyRelease>")
        pump(app.root, 0.08, 3)
        snap(170, (dlg,))
    snap(450, (dlg,))

    # Trigger selection -> open NVDA detail panel
    if entry is not None:
        entry.event_generate("<KeyPress>", keysym="Return")
    wait_until(
        app.root,
        lambda: getattr(app, "_detail", None) is not None,
        timeout=1.5,
    )
    if getattr(app, "_detail", None) is None:
        app.open_detail("NVDA")

    # Wait until detail panel is fully opaque AND news rail is populated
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

    # 3. Detail Panel: 1D Intraday + VWAP + Target/Cost + Visual Tech Strip + EN News
    snap(1650, (panel.win,))

    # 4. Timeframe switch: 1M -> 1Y
    panel.set_tf("1A")
    wait_until(
        app.root,
        lambda: "1A" in panel.series and panel.loading is None,
        timeout=3.0,
    )
    pump(app.root, 0.28, 7)
    snap(1050, (panel.win,))

    panel.set_tf("1Y")
    wait_until(
        app.root,
        lambda: "1Y" in panel.series and panel.loading is None,
        timeout=3.0,
    )
    pump(app.root, 0.28, 7)
    snap(850, (panel.win,))

    # 5. Candlestick mode + smooth crosshair & floating date pill sweep
    panel.toggle_mode()
    pump(app.root, 0.16, 4)
    snap(800, (panel.win,))

    plot = panel._plot
    if plot and plot.get("n", 0) > 4:
        n_pts = plot["n"]
        fracs = [0.16, 0.24, 0.32, 0.40, 0.48, 0.56, 0.64, 0.72, 0.80]
        for i, frac in enumerate(fracs):
            idx = max(0, min(n_pts - 1, int(round(frac * (n_pts - 1)))))
            panel._hover_idx = idx
            panel._draw_hover(idx)
            pump(app.root, 0.05, 2)
            # Pause slightly longer on peak-clarity middle & end stops
            dur = 520 if i == len(fracs) - 1 else 140
            snap(dur, (panel.win,))
        panel._clear_hover()
        pump(app.root, 0.08, 2)

    # 6. Live theme switch showcase (Night -> Neon cyberpunk -> back to Night)
    panel.toggle_mode()
    pump(app.root, 0.14, 4)
    app.set_theme("neon")
    app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
    pump(app.root, 0.25, 6)
    snap(1500, (panel.win,))

    app.set_theme("gece")
    app.root.geometry("+%d+%d" % (WIDGET_X, WIDGET_Y))
    pump(app.root, 0.22, 5)
    snap(650, (panel.win,))

    # 7. Clean close for seamless loop
    panel.close()
    wait_until(app.root, lambda: getattr(app, "_detail", None) is None, timeout=2.0)
    pump(app.root, 0.15, 4)
    snap(450)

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
    for frame, dur in captured:
        cropped = frame.crop(crop)
        rgba = shot.key_out_backdrop(cropped)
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
        "yazıldı: docs/demo.gif (%d kare, %.1fs, %.1f KB)"
        % (len(paletted), total_s, os.path.getsize(OUT) / 1024.0)
    )
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    return 0 if os.path.exists(OUT) else 1


if __name__ == "__main__":
    sys.exit(main())
