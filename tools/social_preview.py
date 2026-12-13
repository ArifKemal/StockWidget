"""GitHub sosyal önizleme görselini (1280x640) mevcut ekran görüntülerinden üretir.

Ağa çıkmaz, uygulamayı çalıştırmaz; docs/ekran-ana.png ve docs/ekran-detay.png
yeniden üretildiyse bu betik de yeniden çalıştırılmalı.

Kullanım:  python tools/social_preview.py
Çıktı:     docs/social-preview.png  (GitHub → Settings → Social preview)
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

W, H = 1280, 640
OUT = os.path.join(ROOT, "docs", "social-preview.png")
FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

BG = "#14161b"
FG = "#f2f3f5"
MUTED = "#8b909b"
ACCENT = "#4c8dff"
GREEN = "#3ddc84"
DIVIDER = "#22262e"


def font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), size)


def paste_card(canvas, shot, box, border=DIVIDER):
    """Görüntüyü köşeleri hafif yuvarlatılmış kart içine yerleştirir.

    Ekran görüntüleri chroma-key ile saydam kenarlı üretilir; saydam bölgeler
    koyu zeminle aynı hizada kalsın diye alfa, yuvarlak maskeyle çarpılır.
    """
    x, y, w, h = box
    shot = shot.convert("RGBA").resize((w, h), Image.LANCZOS)
    # Yarı saydam açık kenar pikselleri koyu zeminde beyaz çerçeve gibi
    # görünüyor — önce zemin rengiyle flatten et, kenar karanlığa karışsın.
    flat = Image.new("RGBA", shot.size, BG)
    flat.alpha_composite(shot)
    shot = flat.convert("RGB")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w, h), radius=14, fill=255)
    frame = Image.new("RGB", (w + 2, h + 2), border)
    canvas.paste(frame, (x - 1, y - 1))
    canvas.paste(shot, (x, y), mask)


def main():
    ana = Image.open(os.path.join(ROOT, "docs", "ekran-ana.png")).convert("RGB")
    detay = Image.open(os.path.join(ROOT, "docs", "ekran-detay.png")).convert("RGB")

    canvas = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(canvas)

    # Sol üst köşede ince accent çizgi — marka vurgusu.
    draw.rectangle((0, 0, W, 6), fill=ACCENT)

    # Detay paneli sağda büyük, ana kart onun önünde sol altta.
    dw = 640
    dh = int(detay.height * dw / detay.width)  # 1332x944 -> ~453
    paste_card(canvas, detay, (W - dw - 48, (H - dh) // 2 + 30, dw, dh))

    aw = 300
    ah = int(ana.height * aw / ana.width)  # 652x600 -> ~276
    paste_card(canvas, ana, (W - dw - 48 - aw // 2, H - ah - 40, aw, ah))

    # Sol metin bloğu.
    title = font("segoeuib.ttf", 84)
    sub = font("segoeui.ttf", 30)
    small = font("segoeui.ttf", 24)
    mono = font("consola.ttf" if os.path.exists(
        os.path.join(FONT_DIR, "consola.ttf")) else "segoeui.ttf", 22)

    x0 = 56
    draw.text((x0, 92), "StockWidget", font=title, fill=FG)
    draw.text((x0, 196), "Always-on-top stock ticker\nfor your Windows desktop",
              font=sub, fill=FG, spacing=8)
    draw.text((x0, 278), "Free, open source, no API key.\nYahoo Finance · US / BIST / crypto",
              font=small, fill=MUTED, spacing=6)

    # Rozet benzeri etiketler — ikişerli iki satır (küçük kartla çakışmasın).
    rows = [["portfolio", "alarms"], ["charts", "news"]]
    ty = 372
    for row in rows:
        tx = x0
        for tag in row:
            tw = int(draw.textlength(tag, font=mono)) + 28
            draw.rounded_rectangle((tx, ty, tx + tw, ty + 38), radius=19,
                                   outline=ACCENT, width=2)
            draw.text((tx + 14, ty + 6), tag, font=mono, fill=ACCENT)
            tx += tw + 14
        ty += 52

    draw.text((x0, H - 84), "github.com/ArifKemal/StockWidget",
              font=small, fill=MUTED)
    draw.text((x0, H - 116), "MIT", font=small, fill=GREEN)

    canvas.save(OUT)
    print("yazıldı: docs/social-preview.png (%dx%d)" % canvas.size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
