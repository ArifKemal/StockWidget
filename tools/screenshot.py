"""README ekran görüntülerini gerçek uygulamadan üretir.

Ağa çıkmaz: `fetch_quote`/`fetch_series`/`fetch_news` sabit, gerçekçi sahte
veriyle değiştirilir; böylece görseller her çalıştırmada aynı çıkar ve piyasa
kapalıyken de üretilebilir. Tepsi kapatılır, ayarlar `build/shot-data` altında
tutulur.

Kullanım:  python tools/screenshot.py
Çıktı:     docs/ekran-ana.png, docs/ekran-detay.png
"""
import json
import os
import random
import shutil
import sys
import time

from PIL import Image, ImageGrab, ImageStat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

SHOT_DIR = os.path.join(ROOT, "docs")
DATA_DIR = os.path.join(ROOT, "build", "shot-data")
BACKDROP = "#e4e8ee"
MARGIN = 26

SYMBOLS = ["AAPL", "MSFT", "NVDA", "GOOGL"]
PRICES = {"AAPL": 228.52, "MSFT": 512.30, "NVDA": 178.44, "GOOGL": 201.15}
CHANGES = {"AAPL": 1.24, "MSFT": -0.38, "NVDA": 2.61, "GOOGL": 0.72}
NAMES = {
    "AAPL": "Apple Inc.",
    "MSFT": "Microsoft Corporation",
    "NVDA": "NVIDIA Corporation",
    "GOOGL": "Alphabet Inc.",
}
EXT = {"AAPL": ("post", 0.42), "NVDA": ("post", 0.68)}
POSITIONS = {
    "AAPL": {"qty": 12, "avg": 185.4, "target": 250, "note": "long term"},
    "MSFT": {"qty": 6, "avg": 405.2},
    "NVDA": {"qty": 8, "avg": 118.7, "target": 200},
}


def write_config(language="en", chart_vwap=True):
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(os.path.join(DATA_DIR, "config.json"), "w",
              encoding="utf-8") as f:
        json.dump({
            "symbols": SYMBOLS,
            "theme": "gece",
            "language": language,
            "opacity": 1.0,
            "density": "normal",
            "chart_vwap": chart_vwap,
            "pf_chart_range": "30",
            "pf_chart_mode": "value",
            "pf_chart_fill": True,
            "pf_chart_cost": True,
            "alloc_chart": "pie",
            "positions": POSITIONS,
            "portfolio_show_cost": True,
            "x": 150,
            "y": 140,
        }, f, indent=2)


def walk(seed, end, n=78, amp=0.012):
    """Sabit tohumla, sonu `end` olan gerçekçi bir gün içi eğri."""
    rnd = random.Random(seed)
    values, value = [], end * (1.0 - amp * 2)
    for _ in range(n):
        value *= 1.0 + rnd.uniform(-amp, amp) * 0.55
        values.append(value)
    scale = end / values[-1] if values[-1] else 1.0
    return [v * scale for v in values]


def make_quote(symbol, include_prepost=True):
    price = PRICES[symbol]
    pct = CHANGES[symbol]
    prev = price / (1.0 + pct / 100.0)
    closes = walk(symbol, price)
    ohlc, volumes, times = [], [], []
    now, step = int(time.time()), 300
    for i, close in enumerate(closes):
        opener = closes[i - 1] if i else prev
        ohlc.append((opener, max(opener, close) * 1.0016,
                     min(opener, close) * 0.9984, close))
        volumes.append(int(600_000 + abs(close - opener) * 2_500_000
                           + (i % 7) * 90_000))
        times.append(now - (len(closes) - i) * step)
    quote = {
        "symbol": symbol,
        "name": NAMES[symbol],
        "currency": "USD",
        "exchange": "NasdaqGS",
        "market_state": "REGULAR",
        "timezone": "America/New_York",
        "quote_ts": now - 90,
        "price": price,
        "prev_close": prev,
        "change_pct": pct,
        "change_abs": price - prev,
        "ext_session": None,
        "ext_price": None,
        "ext_change_pct": None,
        "ext_change_abs": None,
        "open": round(closes[0], 2),
        "day_high": round(max(closes), 2),
        "day_low": round(min(closes), 2),
        "high_52w": round(price * 1.28, 2),
        "low_52w": round(price * 0.61, 2),
        "volume": 48_312_400,
        "spark": closes,
        "spark_times": times,
        "spark_volumes": volumes,
        "spark_ohlc": ohlc,
    }
    if include_prepost and symbol in EXT:
        session, extra = EXT[symbol]
        quote["ext_session"] = session
        quote["ext_price"] = round(price * (1.0 + extra / 100.0), 2)
        quote["ext_change_pct"] = round(pct + extra, 2)
        quote["ext_change_abs"] = round(quote["ext_price"] - prev, 2)
    return quote


def make_series(symbol, tf):
    """1H / 1A / 1Y sekmeleri için sabit sahte seri."""
    count = {"1H": 110, "1A": 62, "1Y": 150}[tf]
    step = {"1H": 1800, "1A": 86400, "1Y": 86400}[tf]
    price = PRICES[symbol]
    now = int(time.time())
    closes = walk("%s-%s" % (symbol, tf), price, count, amp=0.02)
    ohlc, volumes, times = [], [], []
    for i, close in enumerate(closes):
        opener = closes[i - 1] if i else close
        ohlc.append((opener, max(opener, close) * 1.004,
                     min(opener, close) * 0.996, close))
        volumes.append(int(2_000_000 + (i % 5) * 400_000))
        times.append(now - (count - i) * step)
    return {"closes": closes, "times": times,
            "volumes": volumes, "ohlc": ohlc}


def make_news(symbol, name, profile, language, company_only=False):
    """Detay panelinin haber rayını ağa çıkmadan doldurur."""
    del profile, company_only
    now = time.time()
    short = name.replace(" Inc.", "").replace(" Corporation", "")
    if language == "en":
        rows = [
            ("%s AI demand outlook raised by analysts" % short,
             "Reuters", 18),
            ("%s next-gen product cycle in focus on Wall Street" % short,
             "Bloomberg", 54),
            ("%s edges higher in extended-hours trading" % symbol,
             "MarketWatch", 96),
            ("Investors watch %s upcoming earnings calendar" % short,
             "Barron's", 155),
            ("Sector valuation snapshot for %s and peers" % short,
             "Yahoo Finance", 220),
        ]
    else:
        rows = [
            ("%s için yapay zekâ beklentileri güncellendi" % short,
             "Reuters", 18),
            ("%s yeni ürün döngüsüyle analist odağında" % short,
             "Bloomberg", 54),
            ("%s hissesinde seans sonrası hareket" % symbol,
             "MarketWatch", 96),
            ("Yatırımcılar %s bilanço takvimini izliyor" % short,
             "Barron's", 155),
            ("%s için sektör karşılaştırması" % short,
             "Yahoo Finance", 220),
        ]
    return {
        "source": "Google News",
        "items": [
            {
                "title": title,
                "url": "https://example.com/news-%d" % i,
                "source": source,
                "ts": now - minutes * 60,
            }
            for i, (title, source, minutes) in enumerate(rows, 1)
        ],
    }


def make_portfolio_history(days=30):
    """Portföy performans grafiği için 30 günlük gerçekçi sabit geçmiş."""
    import datetime

    # Mevcut demo portföyünün yaklaşık değeri (~$7,264.76) ve maliyeti (~$5,605.60)
    end_val = 7264.76
    cost_val = 5605.60
    rnd = random.Random("sw-demo-pf-history")
    vals = []
    cur_v = 6480.0
    for i in range(days):
        drift = 0.0042 if i % 4 != 1 else -0.0035
        cur_v *= 1.0 + drift + rnd.uniform(-0.009, 0.011)
        vals.append(cur_v)
    scale = end_val / vals[-1] if vals[-1] else 1.0
    vals = [round(v * scale, 2) for v in vals]
    today = datetime.date.today()
    entries = []
    for i, v in enumerate(vals):
        day = (today - datetime.timedelta(days=days - 1 - i)).isoformat()
        entries.append({
            "date": day,
            "totals": {
                "USD": {"value": v, "cost": cost_val},
            },
        })
    return entries


def make_sec_xray(symbol, force=False, instrument_type=""):
    """SEC EDGAR Röntgen penceresi için ağa çıkmayan gerçekçi sahte veri."""
    del force, instrument_type
    sym = (symbol or "NVDA").upper()
    return {
        "status": "ok",
        "symbol": sym,
        "cik": "0001045810",
        "company_name": NAMES.get(sym, sym),
        "edgar_url": "https://www.sec.gov/edgar/browse/?CIK=0001045810",
        "cash": 43_200_000_000.0,
        "debt": 8_460_000_000.0,
        "cash_date": "2026-10-26",
        "cash_positive": True,
        "runway_months": None,
        "monthly_ocf": 5_420_000_000.0,
        "dilution_1y_pct": -0.8,
        "dilution_count_180d": 0,
        "dilution_filings": [],
        "critical_8k_count_90d": 0,
        "critical_8k_90d": [],
        "form4_90d": 3,
        "rule144_90d": 0,
        "insider_buy_usd_90d": 0.0,
        "insider_sell_usd_90d": 4_200_000.0,
        "cash_history": [
            {"date": "2026-01-26", "value": 31_400_000_000.0},
            {"date": "2026-04-27", "value": 34_800_000_000.0},
            {"date": "2026-07-27", "value": 38_500_000_000.0},
            {"date": "2026-10-26", "value": 43_200_000_000.0},
        ],
        "shares_history": [
            {"date": "2026-01-26", "value": 24_620_000_000.0},
            {"date": "2026-04-27", "value": 24_560_000_000.0},
            {"date": "2026-07-27", "value": 24_490_000_000.0},
            {"date": "2026-10-26", "value": 24_420_000_000.0},
        ],
        "recent_filings": [
            {
                "form": "10-Q",
                "date": "2026-11-20",
                "url": "https://www.sec.gov/edgar/browse/?CIK=0001045810",
                "items_label": "Quarterly report",
                "critical": False,
            },
            {
                "form": "8-K",
                "date": "2026-11-19",
                "url": "https://www.sec.gov/edgar/browse/?CIK=0001045810",
                "items_label": "2.02 Earnings",
                "critical": False,
            },
            {
                "form": "4",
                "date": "2026-11-12",
                "url": "https://www.sec.gov/edgar/browse/?CIK=0001045810",
                "items_label": "Insider filing",
                "critical": False,
            },
        ],
    }


def key_out_backdrop(image, color=BACKDROP, lo=8, hi=44):
    """Düz backdrop rengini alfa kanalına çevirir (flood-fill chroma-key).

    Saf renk-uzaklığına bakmak yetmez: beyaz metnin anti-alias pikselleri
    backdrop'a yakın tondadır ve içeride key'lenir (GIF'te bozuk font).
    Bu yüzden yalnızca görüntü kenarına BAĞLI backdrop bölgesi saydamlaşır;
    içeride kalan yakın-ton pikseller opak kalır. Kenar geçişi (lo..hi)
    yalnızca dış bölgeye komşu piksellerde yumuşatılır.
    """
    import numpy as np
    from scipy import ndimage

    rgb = np.array(image.convert("RGB")).astype(np.int16)
    bg = np.array(Image.new("RGB", (1, 1), color).getpixel((0, 0)),
                  dtype=np.int16)
    dist = np.abs(rgb - bg).max(axis=2)
    near = dist <= lo
    mid = (dist > lo) & (dist < hi)

    labels, _n = ndimage.label(near)
    border = np.unique(np.concatenate([
        labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]))
    border = border[border != 0]
    outside = np.isin(labels, border)

    alpha = np.full(dist.shape, 255, dtype=np.uint8)
    alpha[outside] = 0
    # Yumuşak kenar yalnızca dış bölgenin 1-2 px çevresinde; içerisi hep opak.
    edge = ndimage.binary_dilation(outside, iterations=2) & mid
    if edge.any():
        frac = (dist[edge] - lo) / float(hi - lo)
        alpha[edge] = np.clip(frac * 255.0, 0, 255).astype(np.uint8)

    out = image.convert("RGB").convert("RGBA")
    out.putalpha(Image.fromarray(alpha, mode="L"))
    return out


def grab(app, tk, boxes, name, top=None):
    """boxes: [(x, y, w, h), ...]; birleşimi arka planla birlikte kırpar."""
    x1 = min(b[0] for b in boxes) - MARGIN
    y1 = min(b[1] for b in boxes) - MARGIN
    x2 = max(b[0] + b[2] for b in boxes) + MARGIN
    y2 = max(b[1] + b[3] for b in boxes) + MARGIN
    backdrop = tk.Toplevel(app.root)
    backdrop.overrideredirect(True)
    backdrop.configure(bg=BACKDROP)
    backdrop.geometry("%dx%d+%d+%d" % (x2 - x1, y2 - y1, x1, y1))
    # Arka plan topmost OLMAMALI: aksi halde widget'ı örtüp boş görüntü
    # yakalanmasına yol açıyor (topmost pencereler arasında z-sırası garanti
    # değil). Widget zaten topmost; arka planı onun altına indir.
    backdrop.attributes("-topmost", False)
    backdrop.lower(app.root)
    for window in (app.root, top):
        if window is not None:
            try:
                window.lift()
            except tk.TclError:
                pass
    app.root.update_idletasks()
    app.root.update()
    time.sleep(0.3)
    image = ImageGrab.grab(bbox=(x1, y1, x2, y2)).convert("RGB")
    # Boş/tek renk yakalama, iyi README görsellerini ezmesin.
    if max(ImageStat.Stat(image).stddev) < 3.0:
        print("uyarı: %s boş yakalandı; dosya korundu" % name)
        try:
            backdrop.destroy()
        except tk.TclError:
            pass
        return False
    # Pencere gölgesi/border'ı kapalı bir opak halka oluşturup backdrop'u
    # içeride hapsediyor (flood-fill ulaşamıyor). Önce içerik birleşimine
    # sıkı kırp — halka kesilir, kalan ince zemin key'lenir.
    cx1 = max(0, min(b[0] for b in boxes) - x1 - 1)
    cy1 = max(0, min(b[1] for b in boxes) - y1 - 1)
    cx2 = min(image.width, max(b[0] + b[2] for b in boxes) - x1 + 1)
    cy2 = min(image.height, max(b[1] + b[3] for b in boxes) - y1 + 1)
    image = image.crop((cx1, cy1, cx2, cy2))
    key_out_backdrop(image).save(os.path.join(SHOT_DIR, name))
    print("yazıldı: docs/%s" % name)
    try:
        backdrop.destroy()
    except tk.TclError:
        pass
    return True


def stop(app):
    try:
        app.stop_flag.set()
        app.wake.set()
        app.root.quit()
        app.root.destroy()
    except Exception:
        pass


def main():
    os.environ["SW_DISABLE_TRAY"] = "1"
    os.environ["SW_SCALE"] = "2.0"
    os.environ.pop("SW_SMOKE", None)
    os.makedirs(SHOT_DIR, exist_ok=True)
    write_config(language="en", chart_vwap=True)
    os.environ["SW_DATA_DIR"] = DATA_DIR

    import tkinter as tk
    import stock_widget as sw

    sw.fetch_quote = make_quote
    sw.fetch_series = make_series
    sw.fetch_news = make_news
    # Gerçek kısayol kaydı, çalışan kopyayla çakışıp "kaydedilemedi" gösterirdi.
    sw.hotkey_loop = lambda events, stop_flag: events.put("registered")

    app = sw.StockWidget()
    app.check_updates = lambda silent=False: None
    app.root.update_idletasks()
    app.root.update()
    app.apply_data({sym: make_quote(sym) for sym in SYMBOLS}, False)
    app.root.geometry("+150+140")
    app.root.update()

    box = (app.root.winfo_rootx(), app.root.winfo_rooty(),
           app.root.winfo_width(), app.root.winfo_height())
    ok = grab(app, tk, [box], "ekran-ana.png")

    app.open_detail("AAPL")
    for _ in range(40):
        app.root.update()
        time.sleep(0.03)
    panel = app._detail
    if panel is not None:
        try:
            panel.win.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        app.root.update()
        pbox = (panel.win.winfo_rootx(), panel.win.winfo_rooty(),
                panel.win.winfo_width(), panel.win.winfo_height())
        ok = grab(app, tk, [pbox], "ekran-detay.png",
                  top=panel.win) and ok

    stop(app)
    shutil.rmtree(DATA_DIR, ignore_errors=True)
    if not ok:
        print("görüntü yakalanamadı; mevcut dosyalar korundu")
        return 1
    print("tamam")
    return 0


if __name__ == "__main__":
    sys.exit(main())
