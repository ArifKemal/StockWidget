"""README/tanıtım için demo GIF'i gerçek uygulamadan kaydeder.

`tools/screenshot.py` ile aynı sahte veri düzeneğini kullanır (ağa çıkmaz);
senaryo: widget → Ctrl+K paletiyle NVDA detayı → 1A/1Y sekmeleri → mum modu →
hover → kapanış. Kareler sabit bir yakalama alanından alınır, sonunda tek GIF
olarak birleştirilir.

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

import tools.screenshot as shot  # noqa: E402  (sahte veri düzeneği)

OUT = os.path.join(ROOT, "docs", "demo.gif")
DATA_DIR = shot.DATA_DIR  # write_config buraya yazar; ayni olmali
BACKDROP = "#e4e8ee"

# Ölçülen yerleşim (SW_SCALE=1.0, widget +60+80):
# widget 300x274 @ (60,80); palet widget üstünde; panel 640x446 @ (368,80).
# Yakalama alanı = içerik birleşimi + 16px kenar payı; boş/sabit bölge yok.
# Ölçek 1.0 olduğu için kareler yeniden boyutlandırılmaz — resize interpolasyonu
# metin kenarlarını bozuyordu (dark zeminde renk saçılması).
CAP_X, CAP_Y = 44, 64
CAP_W, CAP_H = 980, 478
FINAL_W = CAP_W
FPS_MS = 160
END_MS = 13400


def find_entry(widget):
    """Palet diyalogu içindeki ilk Entry'yi bul (modern_entry sarmalayıcısı)."""
    import tkinter as tk
    if isinstance(widget, tk.Entry):
        return widget
    for child in widget.winfo_children():
        found = find_entry(child)
        if found is not None:
            return found
    return None


def main():
    os.environ["SW_DISABLE_TRAY"] = "1"
    os.environ["SW_SCALE"] = "1.0"
    os.environ.pop("SW_SMOKE", None)
    shot.write_config()
    os.environ["SW_DATA_DIR"] = DATA_DIR

    import tkinter as tk
    import stock_widget as sw

    sw.fetch_quote = shot.make_quote
    sw.fetch_series = shot.make_series
    sw.fetch_news = shot.make_news
    sw.hotkey_loop = lambda events, stop_flag: events.put("registered")

    app = sw.StockWidget()
    app.check_updates = lambda silent=False: None
    app.root.update_idletasks()
    app.root.update()
    app.apply_data({s: shot.make_quote(s) for s in shot.SYMBOLS}, False)
    app.root.geometry("+60+80")
    app.root.update()

    # Sabit yakalama alanının zeminini kapla — kareler tutarlı boyutta çıkar.
    backdrop = tk.Toplevel(app.root)
    backdrop.overrideredirect(True)
    backdrop.configure(bg=BACKDROP)
    backdrop.geometry("%dx%d+%d+%d" % (CAP_W, CAP_H, CAP_X, CAP_Y))
    backdrop.attributes("-topmost", False)
    backdrop.lower(app.root)
    app.root.update()

    frames = []
    state = {"t": 0, "entry": None, "panel_fallback": False}

    def open_palette():
        app.toggle_command_palette()
        app.root.update()

    def type_char(ch):
        dlg = getattr(app, "_palette_dlg", None)
        if dlg is None:
            return
        if state["entry"] is None:
            state["entry"] = find_entry(dlg)
        if state["entry"] is not None:
            state["entry"].insert("end", ch)
            state["entry"].event_generate("<KeyRelease>")

    def press_enter():
        entry = state["entry"]
        if entry is not None:
            # KeyPress eşzamanlı işlenir ve paleti yok eder; başka olay üretme.
            entry.event_generate("<KeyPress>", keysym="Return")
        # Palet Enter'ı yutmadıysa doğrudan aç — kayıt asla yarım kalmasın.
        app.root.after(
            350,
            lambda: app.open_detail("NVDA") if getattr(app, "_detail", None)
            is None else None,
        )

    def set_tf(tf):
        return lambda: getattr(app, "_detail", None) and app._detail.set_tf(tf)

    def toggle_mode():
        panel = getattr(app, "_detail", None)
        if panel is not None:
            panel.toggle_mode()

    def hover(frac):
        def run():
            panel = getattr(app, "_detail", None)
            if panel is None:
                return
            width = panel.canvas.winfo_width()
            height = panel.canvas.winfo_height()
            panel.canvas.event_generate(
                "<Motion>", x=int(width * frac), y=int(height * 0.45))
        return run

    def close_panel():
        panel = getattr(app, "_detail", None)
        if panel is not None:
            panel.close()

    steps = [
        (1400, open_palette),
        (1750, lambda: type_char("n")),
        (1950, lambda: type_char("v")),
        (2500, press_enter),
        (5200, set_tf("1A")),
        (6800, set_tf("1Y")),
        (8300, toggle_mode),
        (9500, hover(0.35)),
        (9800, hover(0.55)),
        (10100, hover(0.75)),
        (10800, toggle_mode),
        (11800, close_panel),
    ]

    start = time.time()
    state["end_elapsed"] = END_MS

    def tick():
        elapsed = (time.time() - start) * 1000.0
        while steps and elapsed >= steps[0][0]:
            _, action = steps.pop(0)
            try:
                action()
            except Exception as exc:  # kayıt hiçbir adımda ölmemeli
                print("adım atlandı: %r" % exc)
        app.root.update()
        frame = ImageGrab.grab(bbox=(CAP_X, CAP_Y, CAP_X + CAP_W,
                                     CAP_Y + CAP_H)).convert("RGB")
        frames.append(frame)
        if elapsed < END_MS:
            app.root.after(FPS_MS, tick)
        else:
            state["end_elapsed"] = elapsed
            finish()

    def finish():
        try:
            backdrop.destroy()
        except tk.TclError:
            pass
        try:
            app.stop_flag.set()
            app.wake.set()
            app.root.quit()
        except Exception:
            pass
        assemble()

    def assemble():
        crop_w = 1008 - 60 + 2
        crop_h = 526 - 80 + 2
        size = (crop_w, crop_h)  # resize yok: capture zaten final olcekte
        frame_ms = int(state["end_elapsed"] / max(1, len(frames)))
        # Pencere gölgesi halkasının hapsettiği backdrop'u kes: içerik
        # birleşimi (60,80)-(1008,526) ekran koordinatı, capture (44,64).
        crop = (60 - CAP_X - 1, 80 - CAP_Y - 1,
                1008 - CAP_X + 1, 526 - CAP_Y + 1)
        paletted = []
        for frame in frames:
            frame = frame.crop(crop)
            if size != frame.size:
                frame = frame.resize(size, Image.LANCZOS)
            rgba = shot.key_out_backdrop(frame)
            # GIF tek bit alfa ister: yarim tonlar ikilik olmasin diye once
            # saydam pikseli palette disina itip index 254'e sabitliyoruz.
            alpha = np.array(rgba.getchannel("A"))
            q = rgba.convert("RGB").quantize(
                colors=254, method=Image.Quantize.MEDIANCUT,
                dither=Image.Dither.NONE)
            arr = np.array(q).copy()
            arr[alpha < 128] = 254
            out = Image.fromarray(arr, mode="P")
            # Not: `out.palette = q.palette` ataması convert/save sırasında
            # uygulanmıyor (Pillow tuzağı) — putpalette zorunlu.
            pal = q.getpalette() or []
            pal += [0] * (768 - len(pal))
            out.putpalette(pal)
            out.info["transparency"] = 254
            paletted.append(out)
        paletted[0].save(
            OUT,
            save_all=True,
            append_images=paletted[1:],
            duration=frame_ms,
            loop=0,
            optimize=False,
            disposal=2,
            transparency=254,
        )
        print("yazıldı: docs/demo.gif (%d kare, %.1f KB)"
              % (len(frames), os.path.getsize(OUT) / 1024.0))
        try:
            app.root.destroy()
        except Exception:
            pass

    app.root.after(FPS_MS, tick)
    app.root.mainloop()
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    return 0 if os.path.exists(OUT) else 1


if __name__ == "__main__":
    sys.exit(main())
