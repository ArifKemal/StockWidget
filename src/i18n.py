"""Minimal TR/EN arayüz çevirisi.

Tk widget'ları oluşturulurken metin `tr()` üzerinden geçirilir. Varsayılan dil
Türkçe olduğu için mevcut davranış ve testler değişmez. Dil değişince yeni
oluşturulan tüm Label/Button/Menu/Canvas metinleri çevrilir.

Kapsam: kullanıcı arayüzü metinleri. Log, CLI çıktısı ve config anahtarları
çevrilmez.
"""
from __future__ import annotations

import re
from typing import Callable

_LANGUAGE = "tr"
_INSTALLED = False

_DIRECT: dict[str, str] = {
    "TAKİP LİSTESİ": "WATCHLIST",
    "Portföy": "Portfolio",
    "son güncelleme": "last update",
    "önbellek": "cached",
    "Son veri": "Last data",
    "son veri": "last data",
    "çevrimdışı": "offline",
    "yükleniyor…": "loading…",
    "güncelleniyor…": "updating…",
    "son güncelleme %s": "last update %s",
    "adet gir": "enter qty",
    "farklı para birimi": "mixed currency",
    "bugün %+.2f": "today %+.2f",
    "Ayarlar…": "Settings…",
    "Ayarlar": "Settings",
    "Sembol ekle / çıkar…": "Add / remove symbols…",
    "Gruplar…": "Groups…",
    "Gruplar": "Groups",
    "Portföy…": "Portfolio…",
    "Alarmlar…": "Alarms…",
    "Alarmlar": "Alarms",
    "Alarmları 1 saat sustur": "Mute alarms for 1 hour",
    "Alarm susturmayı kaldır": "Unmute alarms",
    "Alarm susturma kaldırıldı": "Alarm mute cleared",
    "Odak modu": "Focus mode",
    "Grup": "Group",
    "Tümü": "All",
    "Hızlı çıkar": "Quick remove",
    "Sıralama": "Sort",
    "Elle": "Manual",
    "Değişim %": "Change %",
    "Sembol": "Symbol",
    "Portföy değeri": "Portfolio value",
    "Yenile": "Refresh",
    "Güncelleme denetle…": "Check for updates…",
    "Gizle": "Hide",
    "Çıkış": "Quit",
    "Göster / Gizle": "Show / Hide",
    "Semboller…": "Symbols…",
    "Semboller": "Symbols",
    "Windows'ta otomatik başlat": "Start with Windows",
    "Önceki sembol": "Previous symbol",
    "Sonraki sembol": "Next symbol",
    "Yukarı taşı": "Move up",
    "Aşağı taşı": "Move down",
    "Sembolü kopyala": "Copy symbol",
    "Fiyatı kopyala": "Copy price",
    "Yahoo Finance'te aç": "Open in Yahoo Finance",
    "Yahoo Finance · NQ gecikmeli": "Yahoo Finance · NQ delayed",
    "HABERLER": "NEWS",
    "HABER": "NEWS",
    "Haberler": "News",
    "haberler yükleniyor…": "loading news…",
    "haber bulunamadı": "no news found",
    "haber yok": "no news",
    "tekrar dene": "retry",
    "Haberleri göster": "Show news",
    "Haber tarafı": "News side",
    "Sadece şirket haberleri": "Company news only",
    "Haber yoğunluğu": "News density",
    "Rahat": "Comfortable",
    "Detay panelinde 5 güncel başlık": "5 recent headlines in detail",
    "Grafiğin solunda veya sağında": "Left or right of the chart",
    "Genel piyasa bültenlerini ayıklar": "Filters out general market roundups",
    "Rahat veya kompakt başlık aralığı": "Comfortable or compact spacing",
    "Sağ": "Right",
    "Sol": "Left",
    "Kaynak: Yahoo Finance; yedek: Nasdaq.":
        "Source: Yahoo Finance; fallback: Nasdaq.",
    "Kaynak: Yahoo Finance; yedek: Nasdaq (gecikmeli veri).":
        "Source: Yahoo Finance; fallback: Nasdaq (delayed data).",
    "Listeden çıkar": "Remove from list",
    "Sadece bunu göster": "Show only this",
    "Odak modundan çık": "Exit focus mode",
    "Hedef fiyata alarm kur": "Set target alarm",
    "Gün aralığı": "Day range",
    "Açılış": "Open",
    "Önceki kapanış": "Previous close",
    "Hacim": "Volume",
    "52 hafta": "52 week",
    "gün içi": "intraday",
    "şimdi": "now",
    "1G": "1D",
    "1H": "1W",
    "1A": "1M",
    "7G": "7D",
    "30G": "30D",
    "90G": "90D",
    "Pasta": "Donut",
    "Çubuk": "Bar",
    "Oto": "Auto",
    "mum": "candles",
    "çizgi": "line",
    "veri yok": "no data",
    "grafik yüklenemedi": "chart unavailable",
    "hedef": "target",
    "maliyet": "cost",
    "kapalı": "closed",
    "açık": "open",
    "çoklu": "multi",
    "24s": "24/7",
    "PÖ": "PRE",
    "PS": "POST",
    "PÖ/PS": "PRE/POST",
    "GÖRÜNÜM": "APPEARANCE",
    "VERİ": "DATA",
    "DAVRANIŞ": "BEHAVIOR",
    "GELİŞMİŞ": "ADVANCED",
    "Tema": "Theme",
    "Gece": "Night",
    "Slate": "Slate",
    "Grafit": "Graphite",
    "Açık": "Light",
    "Kontrast": "High contrast",
    "Neon": "Neon",
    "Siber": "Cyber",
    "Synth": "Synth",
    "Blade": "Blade",
    "Normal": "Normal",
    "Kompakt": "Compact",
    "güncelleniyor": "updating",
    "az önce": "just now",
    "Dil / Language": "Language",
    "Opaklık": "Opacity",
    "Yoğunluk": "Density",
    "Her zaman üstte": "Always on top",
    "Konumu sıfırla": "Reset position",
    "Piyasa açıkken": "Market open",
    "Piyasa kapalıyken": "Market closed",
    "Yenileme aralığı": "Refresh interval",
    "Piyasa kapalıyken durdur": "Pause when closed",
    "Gece isteğini durdur": "Pause requests at night",
    "Piyasa öncesi/sonrası": "Pre/post market",
    "Kapatınca tepsiye gizle": "Hide to tray on close",
    "Otomatik başlatma": "Start with Windows",
    "Ayar dosyası": "Config file",
    "Klasörü aç": "Open folder",
    "Tanılama paketi": "Diagnostics package",
    "Oluştur": "Create",
    "Sıfırla": "Reset",
    "Kapat": "Close",
    "Kaydet": "Save",
    "Ekle": "Add",
    "Değişiklikler anında uygulanır.":
        "Changes apply immediately.",
    "Değişiklikler Kaydet ile uygulanır.":
        "Changes apply with Save.",
    "TOPLAM DEĞER": "TOTAL VALUE",
    "MALİYET": "COST",
    "K/Z": "P/L",
    "ADET": "QTY",
    "ORTALAMA": "AVERAGE",
    "DEĞER": "VALUE",
    "SEMBOL · HEDEF · NOT": "SYMBOL · TARGET · NOTE",
    "Günlük değişim": "Day change",
    "Kartta maliyeti göster": "Show cost on card",
    "Portföy miktarını gizle": "Hide portfolio amount",
    "Portföy boş.": "Portfolio empty.",
    "Adet, maliyet, hedef ve not gir; boş adet satırı siler.":
        "Enter qty, cost, target and note; empty qty removes the row.",
    "Değiştirme henüz yok": "No change yet",
    "Diğer pencerelerin üstünde kalır": "Stays above other windows",
    "Göster / gizle kısayolu": "Show / hide shortcut",
    "Kapalıysa ✕ uygulamayı kapatır": "If off, ✕ quits the app",
    "Kartı sağ alta taşır": "Moves the card to bottom right",
    "Log + sistem özeti (portföy gizlenir)":
        "Log + system summary (portfolio hidden)",
    "Oturum açılınca başlar": "Starts at sign-in",
    "PÖ / PS fiyat ve değişimi göster": "Show pre/post price and change",
    "Son güncelleme": "Last update",
    "Türkçe": "Turkish",
    "İstek göndermez, açılışı bekler": "Sends no requests, waits for open",
    "20:05–04:00 ET arası istek yok": "No requests between 20:05–04:00 ET",
    "Gece isteği duruyor.": "Night requests paused.",
    "Gece isteği sürüyor.": "Night requests running.",
    "geçersiz": "invalid",
    "geçersiz sayı.": "invalid number.",
    "maliyet yok": "no cost",
    "ALARMLAR": "ALARMS",
    "ÜSTÜNDE": "ABOVE",
    "ALTINDA": "BELOW",
    "DEĞİŞİM %": "CHANGE %",
    "KÂR %": "PROFIT %",
    "ZARAR %": "LOSS %",
    "Sessiz saat": "Quiet hours",
    "Son alarmlar": "Recent alarms",
    "Alarmları düzenle…": "Edit alarms…",
    "Alarmları kaldır": "Clear alarms",
    "Fiyat girerek alarm kur…": "Set alarm by price…",
    "ALARM FİYATI": "ALARM PRICE",
    "Alarm fiyatı": "Alarm price",
    "Grafik aralığının dışında bir seviye de olabilir.":
        "The level may be outside the chart range.",
    "Üstünde alarm kur": "Set alarm above",
    "Altında alarm kur": "Set alarm below",
    "Geçerli, pozitif bir fiyat gir.": "Enter a valid positive price.",
    "İptal": "Cancel",
    "üst alarm": "upper alarm",
    "alt alarm": "lower alarm",
    "Boş alan alarm yok demektir. Eşik aşıldığında bir kez tepsi bildirimi gelir; fiyat geri dönünce alarm yeniden kurulur. Kâr/Zarar % alanları pozisyon maliyetine göredir.":
        "Empty field means no alarm. A tray notification is shown once when "
        "the threshold is crossed; it re-arms when the price returns. "
        "Profit/Loss % uses the position cost.",
    "SEMBOL GRUPLARI": "SYMBOL GROUPS",
    "Grup adı yaz; boş bırakılan sembol grupsuz kalır. Menüdeki Grup filtresinden seçebilirsin.":
        "Type a group name; empty symbols stay ungrouped. "
        "Use the Group filter in the menu.",
    "Takip listesi": "Watchlist",
    "(liste boş)": "(list empty)",
    "(boş)": "(empty)",
    "Portföyü CSV'ye aktar": "Export portfolio to CSV",
    "Tüm dosyalar": "All files",
    "Ayarlar varsayılana döndü.": "Settings reset to defaults.",
    "Konum sıfırlandı.": "Position reset.",
    "Klasör açılamadı.": "Folder could not be opened.",
    "Tanılama paketi oluştur": "Create diagnostics package",
    "Paket yazılamadı:": "Could not write package:",
    "CSV yazılamadı:": "Could not write CSV:",
    "Yeni sürüm": "New version",
    "Güncelleme": "Update",
    "İndirme sayfası açılsın mı?": "Open the download page?",
    "En son sürümü kullanıyorsunuz": "You are up to date",
    "Güncelleme bilgisi alınamadı.": "Could not check for updates.",
    "Geçerli bir ticker yaz (örn. AAPL, ASELS.IS).":
        "Enter a valid ticker (e.g. AAPL, ASELS.IS).",
    "Ticker yazıp Enter'a bas. BIST için .IS (örn. ASELS.IS).":
        "Type a ticker and press Enter. Use .IS for BIST (e.g. ASELS.IS).",
    "Zaman aşımı. Tekrar dene.": "Timed out. Try again.",
    "Bağlantı hatası. İnterneti kontrol edip tekrar dene.":
        "Connection error. Check your internet and try again.",
    "PORTFÖY GEÇMİŞİ · SON 30 KAYIT":
        "PORTFOLIO HISTORY · LAST 30 ENTRIES",
    "Sessiz saat 0–23 arası olmalı.":
        "Quiet hours must be between 0 and 23.",
    "Sessiz saat 0–23 arası tam sayı olmalı.":
        "Quiet hours must be whole numbers between 0 and 23.",
    "Takip listesi boş.": "Watchlist is empty.",
    "Sağ tık → Sembol ekle ile başla.":
        "Right-click → Add symbol to start.",
    "karışık": "mixed",
    "Ayarları sıfırla": "Reset settings",
    "Görünüm, veri ve davranış ayarları varsayılana döner.":
        "Appearance, data and behavior settings return to defaults.",
    "Alarmlar ve sembol grupları da silinir.":
        "Alarms and symbol groups will also be deleted.",
    "Semboller, portföy ve otomatik başlatma korunur.":
        "Symbols, portfolio and autostart are kept.",
    "Devam edilsin mi?": "Continue?",
    "Mini heatmap": "Mini heatmap",
    "Büyük metin": "Large text",
    "Korelasyon matrisi…": "Correlation matrix…",
    "Korelasyon matrisi": "Correlation matrix",
    "Gün içi getiri korelasyonu": "Intraday return correlation",
    "Mevcut grafik serileriyle yerel hesap; ek API isteği yok.":
        "Calculated locally from cached chart series; no extra API requests.",
    "Matris için en az iki sembol gerekli.":
        "At least two symbols are required for the matrix.",
    "Satır rengi": "Row color",
    "Etiket/grup…": "Label/group…",
    "Otomatik": "Automatic",
    "Mavi": "Blue",
    "Turkuaz": "Turquoise",
    "Pembe": "Pink",
    "Yeşil": "Green",
    "Sembolleri değişim rengine göre döşer":
        "Tiles symbols by change color",
    "Erişilebilirlik için satır ve yazıları büyütür":
        "Enlarges rows and text for accessibility",
    "Kenara yapış": "Snap to edge",
    "Bırakınca ekran kenarına hizalar":
        "Aligns to the screen edge when released",
    "Kor:": "Corr:",
    "Ticker modu": "Ticker mode",
    "Yenileme profili": "Refresh profile",
    "Otomatik sembol sayısına göre ölçeklenir":
        "Automatic mode scales with symbol count",
    "Sakin": "Calm",
    "Aktif": "Active",
    "API kullanımı": "API usage",
    "Listeler": "Watchlists",
    "Geçerli listeyi kaydet…": "Save current list…",
    "Liste kaydet": "Save list",
    "Liste adı": "List name",
    "Portföy dağılımı…": "Portfolio allocation…",
    "Portföy dağılımı": "Portfolio allocation",
    "Para birimleri ayrı normalize edilir; kur dönüşümü yok.":
        "Currencies are normalized separately; no FX conversion.",
    "Ses": "Sound",
    "Tek satır kayan yazı; liste görünümünü kapatır":
        "Single-line scrolling tape; replaces the list view",
    "CSV içe aktar": "Import CSV",
    "CSV dışa aktar": "Export CSV",
    "Portföyü CSV'den içe aktar": "Import portfolio from CSV",
    "CSV okunamadı:": "Could not read CSV:",
    "CSV çok büyük; en fazla 1 MB destekleniyor.":
        "CSV is too large; up to 1 MB is supported.",
    "CSV metni UTF-8 veya Windows-1254 değil.":
        "CSV text is not UTF-8 or Windows-1254.",
    "CSV içinde içe aktarılacak geçerli pozisyon yok.":
        "No valid positions to import in the CSV.",
    "İçe aktarılacak pozisyonlar sembol sınırına takıldı.":
        "Positions to import hit the symbol limit.",
    "CSV içe aktarılsın mı?": "Import CSV?",
    "Atlanan satırlar:": "Skipped rows:",
    "Mevcut diğer pozisyonlar korunur.":
        "Other existing positions are kept.",
    "Yedek": "Backup",
    "Yedekle / geri yükle": "Backup / restore",
    "Tam kullanıcı verisi; snapshot hariç":
        "Full user data; excludes snapshot cache",
    "Yedekle": "Back up",
    "Geri yükle": "Restore",
    "StockWidget yedeği oluştur": "Create StockWidget backup",
    "StockWidget yedeğini geri yükle": "Restore StockWidget backup",
    "Yedek yazılamadı.": "Could not write backup.",
    "Yedek okunamadı:": "Could not read backup:",
    "Yedek geri yüklensin mi?": "Restore backup?",
    "Mevcut ayarlar, portföy ve alarmlar değişir.":
        "Current settings, portfolio and alarms will change.",
    "Geri yüklemeden önce mevcut durumun güvenlik kopyası alınır.":
        "A safety copy of the current state is created before restore.",
    "Güvenlik kopyası yazılamadı; geri yükleme durdu.":
        "Could not write safety copy; restore stopped.",
    "Yedek geri yüklendi.": "Backup restored.",
    "Güvenlik kopyası:": "Safety copy:",
    "Config yüklendi; bazı tarihçe dosyaları yazılamadı.":
        "Config restored; some history files could not be written.",
    "Nakit/Hareket…": "Cash/Activity…",
    "Nakit ve hareketler": "Cash and activity",
    "Kur çevirisi yapılmaz; para birimleri ayrı kovada toplanır.":
        "No FX conversion; currencies are totaled in separate buckets.",
    "NAKİT": "CASH",
    "+ Nakit satırı": "+ Cash row",
    "TEMETTÜ / REALİZE K-Z EKLE": "ADD DIVIDEND / REALIZED P/L",
    "Temettü": "Dividend",
    "Realize K/Z": "Realized P/L",
    "Tarih yyyy-aa-gg; tutar sıfır olamaz.":
        "Date yyyy-mm-dd; amount cannot be zero.",
    "HAREKETLER": "ACTIVITY",
    "Henüz nakit veya hareket yok.": "No cash or activity yet.",
    "Geçerli tarih: yyyy-aa-gg": "Valid date: yyyy-mm-dd",
    "Geçerli sıfır olmayan tutar gir.": "Enter a valid non-zero amount.",
    "Geçerli para birimi gir (USD, TRY…).":
        "Enter a valid currency (USD, TRY…).",
    "Temettü tutarı negatif olamaz.": "Dividend amount cannot be negative.",
    "Hareket eklendi; Kaydet ile uygulanır.":
        "Activity added; applies when you save.",
    "Hareket silindi; Kaydet ile uygulanır.":
        "Activity deleted; applies when you save.",
    "Silmek için hareket seç.": "Select an activity to delete.",
    "Seçili hareketi sil": "Delete selected activity",
    "Nakit satırlarını kontrol et.": "Check cash rows.",
    "Temel veriler…": "Fundamentals…",
    "Temel veriler": "Fundamentals",
    "Yahoo verisi; yalnızca bu panel açıldığında istenir, 6 saat önbelleklenir.":
        "Yahoo data; requested only when this panel opens and cached for 6 hours.",
    "F/K": "P/E",
    "İleri F/K": "Forward P/E",
    "Piyasa değeri": "Market cap",
    "Temettü verimi": "Dividend yield",
    "Sektör": "Sector",
    "Endüstri": "Industry",
    "Temel veri alınamadı; Yahoo bu sembol/oturum için veri vermedi.":
        "Fundamentals unavailable; Yahoo returned no data for this symbol/session.",
    "Kaynak Yahoo Finance · önbellek 6 saat":
        "Source Yahoo Finance · 6-hour cache",
    "Grafiği sıfırla": "Reset chart",
    "Karşılaştırma hedefi": "Comparison target",
    "Log ölçek": "Log scale",
    "Seans bantları": "Session bands",
    "RSI paneli": "RSI panel",
    "MACD paneli": "MACD panel",
    "Pozisyonlar…": "Positions…",
    "Dağılım…": "Allocation…",
    "Miktarı gizle": "Hide amount",
    "1 saat sustur": "Mute for 1 hour",
    "Susturmayı kaldır": "Unmute",
    "Mor": "Purple",
    "Portföy pozisyonları": "Portfolio positions",
    "Sembol ekle / çıkar": "Add / remove symbols",
    "KOMUT PALETİ": "COMMAND PALETTE",
    "GÜNLÜK ±% DEĞİŞİM ALARMI": "DAILY ±% CHANGE ALARM",
    "±% Kur": "Set ±%",
    "Geçerli bir yüzde gir (ör. 5).": "Enter a valid percentage (e.g. 5).",
    "Makro şerit": "Macro strip",
    "SPY · QQQ · VIX · USD/TRY tek satır özeti": "Single-line SPY · QQQ · VIX · USD/TRY summary",
    "Makro şerit açık.": "Macro strip on.",
    "Makro şerit kapalı.": "Macro strip off.",
    "Para birimleri ayrı normalize edilir; dilim veya satır üzerine gelerek incele.": "Currencies normalized separately; hover any slice or row to inspect.",
    "Palet": "Palette",
    "GRUPLAR": "GROUPS",
    "PORTFÖY GEÇMİŞİ": "PORTFOLIO HISTORY",
    "TÜMÜ": "ALL",
    "Değer": "Value",
    "Getiri %": "Return %",
    "Dolgu": "Fill",
    "Maliyet": "Cost",
    "Gün içi getiri korelasyonu · hücre üzerine gelerek çift ilişkisini incele.": "Intraday return correlation · hover any cell to inspect pair strength.",
    "Hücre üzerine gelerek iki hissenin korelasyon yorumunu gör.": "Hover a cell to inspect the correlation between two symbols.",
    "PİYASA DEĞERİ": "MARKET CAP",
    "TEMETTÜ": "DIVIDEND",
    "Yenileniyor…": "Refreshing…",
    "Yeni sürüm hazır": "New version available",
    "İndir ve Güncelle": "Download & Update",
    "GitHub'da aç": "Open on GitHub",
    "Tekrar dene": "Retry",
    "İndiriliyor…": "Downloading…",
    "Hazır · SHA-256 doğrulaması zorunludur.": "Ready · SHA-256 verification required.",
    "SHA256SUMS.txt alınıyor ve indirme başlıyor…": "Fetching SHA256SUMS.txt and starting download…",
    "SHA-256 doğrulandı. Güncelleme başlatılıyor…": "SHA-256 verified. Starting update…",
    "Grup adı yaz; boş bırakılan sembol grupsuz kalır.": "Enter a group name; blank leaves the symbol ungrouped.",
    "Boş alan alarm yok demektir. Eşik aşıldığında bir kez tepsi bildirimi gelir; fiyat geri dönünce alarm yeniden kurulur.": "Empty means no alarm. A tray notification fires once on breach and re-arms when price returns.",
    "Fiyatı bilinen pozisyon yok.": "No positions with known prices.",
    "Portföy geçmişi 2. günden itibaren grafik olarak görünür.": "Portfolio history chart appears starting from day 2.",
    "Portföy gizliliği": "Portfolio privacy",
    "Güncelleme denetle": "Check for updates",
    "SEC Röntgen": "SEC X-Ray",
    "SEC Röntgen…": "SEC X-Ray…",
    "Resmi SEC EDGAR verisi · yalnızca açıldığında istenir, 24 saat önbelleklenir.": "Official SEC EDGAR data · fetched on demand, cached 24h.",
    "NAKİT / BORÇ": "CASH / DEBT",
    "1Y SEYRELTME": "1Y DILUTION",
    "Aylık nakit akışı": "Monthly cash flow",
    "SON SEC BİLDİRİMLERİ": "RECENT SEC FILINGS",
    "EDGAR'da aç ↗": "Open EDGAR ↗",
    "Nakit üretiyor": "Cash positive",
    "Temiz (0)": "Clean (0)",
    "SEC EDGAR sorgulanıyor…": "Querying SEC EDGAR…",
    "SEC Röntgen yalnızca ABD borsasındaki şirketler için geçerlidir.": "SEC X-Ray is available for US-listed companies only.",
    "SEC EDGAR kaydı bulunamadı (ETF veya yabancı kod olabilir).": "No SEC EDGAR record found (may be an ETF or foreign ticker).",
    "SEC EDGAR verisi alınamadı; biraz sonra yeniden dene.": "Could not fetch SEC EDGAR data; try again shortly.",
    "Kopyala": "Copy",
    "Özet panoya kopyalandı.": "Summary copied to clipboard.",
    "Kritik 8-K (90g)": "Critical 8-K (90d)",
    "S-3 / 424B (180g)": "S-3 / 424B (180d)",
    "Insider (90g)": "Insider (90d)",
    "SON 4 ÇEYREK TRENDİ": "LAST 4 QUARTERS TREND",
    "Nakit": "Cash",
    "Hisse": "Shares",
    "Yeterli veri yok": "Not enough data",
    "Son 1 yılda özet bildirim yok.": "No summary filings in the last 1 year.",
    "⚠ ETF / ETN kaydı algılandı: SEC seyreltme ve 424B sayıları hisse değil fon/ihraççı bildirimlerini yansıtabilir.":
        "⚠ ETF / ETN detected: SEC dilution and 424B counts may reflect fund/issuer filings rather than equity.",
    "⚠ Bu kod çoklu ETN ihraç eden bir banka CIK'ine eşleşiyor; 424B ve hisse verileri ana ihraççıya aittir.":
        "⚠ This ticker maps to a multi-ETN bank issuer CIK; 424B and share counts belong to the issuing bank.",
    "⚠ XBRL bilanço verisi bulunamadı (özel şirket, Form D veya yabancı ihraççı olabilir).":
        "⚠ No XBRL financial statements found (may be a private, Form D, or foreign issuer).",
    "Fiyat, değişim %, K/Z %, HACIM×, RSI (1–99) ve SMA20 kesişimi.":
        "Price, daily %, P/L %, VOL×, RSI (1–99) and SMA20 cross.",
    "Gün içi getiri korelasyonu · mevcut grafik serilerinden yerel hesap.":
        "Intraday return correlation · computed locally from chart series.",
    "Mevcut takip listesini profil olarak sakla.":
        "Save the current watchlist as a reusable profile.",
    "Tema & Düzen Stüdyosu": "Theme & Layout Studio",
    "Tema & Düzen Stüdyosu…": "Theme & Layout Studio…",
    "Stüdyo…": "Studio…",
    "Özel renk paleti, kart genişliği, rozet ve fontlar":
        "Custom color palette, card width, badges and fonts",
    "Değişiklikler widget üzerinde canlı önizlenir · Esc iptal eder.":
        "Changes preview live on the widget · Esc reverts.",
    "Düzen": "Layout",
    "TEMA ŞABLONU": "THEME PRESET",
    "Tema olarak kaydet": "Save as theme",
    "Sil": "Delete",
    "Konum": "Position",
    "JSON Kopyala": "Copy JSON",
    "JSON Yapıştır": "Paste JSON",
    "ANA RENKLER (DİĞER 14 TON OTOMATİK TÜRETİLİR)":
        "SEED COLORS (14 DERIVED TOKENS AUTO-GENERATED)",
    "Arka plan": "Background",
    "Metin": "Text",
    "Vurgu": "Accent",
    "Yükseliş": "Up / Gain",
    "Düşüş": "Down / Loss",
    "Uyarı": "Warning",
    "▸ Gelişmiş (tüm 20 token)": "▸ Advanced (all 20 tokens)",
    "▾ Gelişmiş (tüm 20 token)": "▾ Advanced (all 20 tokens)",
    "Otomatiğe dön": "Reset derived",
    "HAZIR DÜZENLER": "LAYOUT PRESETS",
    "Klasik": "Classic",
    "Minimal": "Minimal",
    "Trader": "Trader",
    "SATIR ÖĞELERİ": "ROW ELEMENTS",
    "Sol renk şeridi": "Left color stripe",
    "Sparkline grafiği": "Sparkline chart",
    "Mini hacim": "Mini volume bars",
    "Şirket adı": "Company name",
    "Satır K/Z %": "Row P/L %",
    "Portföy alt şeridi": "Portfolio footer bar",
    "BOYUT VE STİL": "SIZE & STYLE",
    "Kart genişliği": "Card width",
    "Köşe yuvarlaklığı": "Corner radius",
    "Değişim rozeti": "Change badge",
    "Hap": "Pill",
    "Köşeli": "Square",
    "Sade": "Minimal",
    "TİPOGRAFİ": "TYPOGRAPHY",
    "Arayüz fontu": "UI font",
    "Fiyat fontu (mono)": "Price font (mono)",
    "Varsayılan": "Default",
    "Uygula ve Kaydet": "Apply & Save",
    "Önce bir tema adı gir.": "Enter a theme name first.",
    "En fazla 20 özel tema kaydedilebilir.": "At most 20 custom themes can be saved.",
    "Tema JSON panoya kopyalandı.": "Theme JSON copied to clipboard.",
    "Panoya kopyalanamadı.": "Could not copy to clipboard.",
    "Panoda metin bulunamadı.": "No text found on clipboard.",
    "Geçersiz tema JSON'u.": "Invalid theme JSON.",
    "Tema JSON metni boş.": "Theme JSON text is empty.",
    "Geçersiz JSON biçimi.": "Invalid JSON format.",
    "Tema JSON nesne olmalıdır.": "Theme JSON must be an object.",
    "En az arka plan ve metin hex rengi gerekli.":
        "At least background and text hex colors are required.",
    "Türetilmiş 14 token otomatiğe sıfırlandı.":
        "Derived 14 tokens reset to auto.",
    "Düzen şablonu uygulandı.": "Layout preset applied.",
    "Kontrast %.1f:1 · %s": "Contrast %.1f:1 · %s",
    "⚠ Düşük kontrast %.1f:1": "⚠ Low contrast %.1f:1",
    "PALET ÇIKAR": "EXTRACT PALETTE",
    "Duvar kağıdımdan": "From wallpaper",
    "Görselden…": "From image…",
    "Tema çıkarılacak görseli seç": "Choose image to extract theme",
    "Görselden palet çıkarıldı.": "Palette extracted from image.",
    "Masaüstü duvar kağıdı bulunamadı.": "Desktop wallpaper not found.",
    "Görselden tema çıkarılamadı.": "Could not extract theme from image.",
    "Görsel dosyası bulunamadı.": "Image file not found.",
    "Görsel okunamadı.": "Could not read image.",
    "Görselden renk çıkarılamadı.": "Could not extract colors from image.",
    "Treemap": "Treemap",
    "Alan: ağırlık · Renk: günlük değişim %":
        "Area: weight · Color: daily change %",
    "Alan: ağırlık · Renk: K/Z %":
        "Area: weight · Color: P/L %",
    "Geri Al": "Undo",
    "Geçmiş (%s): bu seviye 1 kez geçildi":
        "History (%s): crossed 1 time",
    "Geçmiş (%s): bu seviye %d kez geçildi":
        "History (%s): crossed %d times",
    "Geçmiş (%s): bu seviye henüz geçilmedi":
        "History (%s): not crossed yet",
    "Neler yeni?": "What's new?",
    "Bu sürümde öne çıkan yenilikler.": "Highlights in this release.",
    "Anladım": "Got it",
    "6 ana renkten 20 token türeten canlı editör, duvar kağıdından palet çıkarma, kart genişliği, rozet ve font seçici.":
        "Live editor deriving 20 tokens from 6 seed colors, wallpaper palette extraction, card width, badges and font picker.",
    "Grafik Ölçüm & Treemap": "Chart Measure & Treemap",
    "Detay grafiğinde Shift+Sürükle ile iki nokta arası fiyat/% ölçümü ve Portföy Dağılımı'nda Finviz tarzı Treemap.":
        "Shift+Drag range measurement on the detail chart and Finviz-style Treemap in Portfolio Allocation.",
    "Geri Al Şeridi & Kısayol Rehberi": "Undo Toast & Shortcuts Guide",
    "Sembol/alarm silmede hover'da duraklayan 5 sn Geri Al şeridi, ? / F1 kısayol rehberi ve canlı fiyat tick parlaması.":
        "Hover-pausing 5s Undo toast on symbol/alarm removal, ? / F1 shortcuts cheatsheet and live price tick flash.",
    "4x Anti-Aliased Grafikler & SEC Röntgen": "4x Anti-Aliased Charts & SEC X-Ray",
    "Pürüzsüz PIL eğrileri, alarm geçmişi tetikleme ipucu ve ABD hisseleri için 5 saniyelik SEC EDGAR Röntgen.":
        "Smooth PIL curves, alarm historical hit-count preview and 5-second SEC EDGAR X-Ray for US equities.",
    "Klavye kısayolları": "Keyboard shortcuts",
    "Klavye kısayolları…": "Keyboard shortcuts…",
    "Hızlı gezinme, grafik ölçümü ve pencere kontrolleri.":
        "Quick navigation, chart measure and window controls.",
    "Kısayol ara… (Esc ile kapat)": "Filter shortcuts… (Esc to close)",
    "Eşleşen kısayol bulunamadı.": "No matching shortcuts found.",
    "GENEL": "GENERAL",
    "KART VE LİSTE": "CARD & LIST",
    "DETAY VE GRAFİK": "DETAIL & CHART",
    "STÜDYO VE DİYALOGLAR": "STUDIO & DIALOGS",
    "Widget'ı göster / gizle (genel)": "Show / hide widget (global)",
    "Komut paleti": "Command palette",
    "Fiyatları şimdi yenile": "Refresh prices now",
    "Büyük yazı tipi (erişilebilirlik)": "Large text (accessibility)",
    "Aramayı veya açık pencereyi kapat": "Close search or active dialog",
    "Sembollerde hızlı arama": "Quick filter symbols",
    "Satırlar arasında gezin": "Navigate rows",
    "Seçili sembolün detayını aç": "Open detail for selected symbol",
    "Mini heatmap şeridini aç / kapat": "Toggle mini heatmap strip",
    "Kayan ticker modunu aç / kapat": "Toggle scrolling ticker mode",
    "Odak modunda önceki / sonraki sembol": "Previous / next symbol in focus mode",
    "Sürükle": "Drag",
    "Satır sırasını değiştir veya kartı taşı": "Reorder rows or move the card",
    "Çift tık": "Double-click",
    "Üst / alt çubukta sembol editörünü aç": "Open symbol editor from header/footer",
    "Sağ tık": "Right-click",
    "Satır veya genel bağlam menüsü": "Row or main context menu",
    "Shift+Sürükle": "Shift+Drag",
    "Grafikte iki nokta arası getiri ölç": "Measure price & % change between two points",
    "Grafiğe tıkla": "Click chart",
    "Fiyat üzerinde hızlı alarm kur": "Quick-set price alarm",
    "Üzerinde gez": "Hover",
    "Crosshair ile OHLC ve tarih oku": "Inspect OHLC & date with crosshair",
    "Değişiklikleri kaydet (portföy, gruplar, alarmlar)":
        "Save changes (portfolio, groups, alarms)",
    "Diyalogu kapat veya canlı önizlemeyi iptal et":
        "Close dialog or cancel live preview",
    "Sekme şeridi": "Tab strip",
    "Kapalı": "Off",
    "Sekme şeridinde liste / grup değiştir": "Switch watchlist / group tab",
    "Grup: Tümü": "Group: All",
    "Ayrı": "Separate",
    "Günlük %": "Daily %",
    "K/Z %": "P/L %",
    "kur yok": "no FX",
    "Baz para birimi": "Base currency",
    "Yaklaşan olaylar": "Upcoming catalysts",
    "Yaklaşan olaylar…": "Upcoming catalysts…",
    "Bilanço ve temettü (Ex-Div) takvimi · yalnızca açıldığında sorgulanır.":
        "Earnings & ex-dividend calendar · fetched only when opened.",
    "BU HAFTA": "THIS WEEK",
    "BU AY": "THIS MONTH",
    "SONRASI": "LATER",
    "Sonraki bilanço": "Next earnings",
    "Ex-Div tarihi": "Ex-Div date",
    "Bilanço": "Earnings",
    "Temettü (Ex-Div)": "Dividend (Ex-Div)",
    "Bugün": "Today",
    "Yarın": "Tomorrow",
    "Dün": "Yesterday",
    "Yaklaşan bilanço veya temettü olayı bulunamadı.":
        "No upcoming earnings or dividend events found.",
    "Olaylar sorgulanıyor…": "Fetching events…",
    "Kaynak Yahoo Finance · önbellek 12 saat":
        "Source Yahoo Finance · 12-hour cache",
    "Yahoo hız sınırı (429); önbellekteki veriler gösteriliyor.":
        "Yahoo rate limit (429); showing cached data.",
    "Fiyat seviyesi / not çiz…": "Draw price level / note…",
    "Fiyat seviyesi": "Price level",
    "Seviyeleri temizle": "Clear levels",
    "Destek": "Support",
    "Direnç": "Resistance",
    "Giriş": "Entry",
    "Not": "Note",
    "Etiket": "Label",
    "Renk": "Color",
    "Sürükle (çizgi)": "Drag (line)",
    "Alarm veya fiyat seviyesini dikey sürükle":
        "Drag alarm or price level vertically",
}

_PATTERNS: list[tuple[re.Pattern[str], str | Callable[[re.Match[str]], str]]] = [
    (re.compile(r"^✦ (.+)$"), lambda m: "✦ " + tr(m.group(1))),
    (re.compile(r"^son güncelleme az önce$"), "last update just now"),
    (re.compile(r"^son güncelleme (\d+) dk önce$"),
     r"last update \1 min ago"),
    (re.compile(r"^son güncelleme (\d+) sa önce$"),
     r"last update \1 h ago"),
    (re.compile(r"^son güncelleme (\d+) gün önce$"),
     r"last update \1 d ago"),
    (re.compile(r"^önbellek · az önce$"), "cached · just now"),
    (re.compile(r"^önbellek · (\d+) dk önce$"), r"cached · \1 min ago"),
    (re.compile(r"^önbellek · (\d+) sa önce$"), r"cached · \1 h ago"),
    (re.compile(r"^önbellek · (\d+) gün önce$"), r"cached · \1 d ago"),
    (re.compile(r"^son güncelleme (.+)$"), r"last update \1"),
    (re.compile(r"^önbellek · (.+)$"), r"cached · \1"),
    (re.compile(r"^çevrimdışı · deneniyor…$"), "offline · trying…"),
    (re.compile(r"^çevrimdışı · son başarılı az önce$"),
     "offline · last success just now"),
    (re.compile(r"^çevrimdışı · son başarılı (\d+) dk önce$"),
     r"offline · last success \1 min ago"),
    (re.compile(r"^çevrimdışı · son başarılı (\d+) sa önce$"),
     r"offline · last success \1 h ago"),
    (re.compile(r"^çevrimdışı · son başarılı (\d+) gün önce$"),
     r"offline · last success \1 d ago"),
    (re.compile(r"^çevrimdışı · son başarılı (.+)$"),
     r"offline · last success \1"),
    (re.compile(r"^işlem yok · son veri (.+)$"),
     r"no trades · last data \1"),
    (re.compile(r"^son veri (.+)$"), r"last data \1"),
    (re.compile(r"^Yeni sürüm: (.+)$"), r"New version: \1"),
    (re.compile(r"^Liste: (.+)$"), r"Watchlist: \1"),
    (re.compile(r"^Kur (.+)$"), r"FX \1"),
    (re.compile(r"^Grup: (.+)$"), r"Group: \1"),
    (re.compile(r"^(.+) · Alarm kur…$"), r"\1 · Set alarm…"),
    (re.compile(r"^Üstünde alarm kur · (.+)$"),
     r"Set alarm above · \1"),
    (re.compile(r"^Altında alarm kur · (.+)$"),
     r"Set alarm below · \1"),
    (re.compile(r"^Hedef fiyata alarm kur \((.+)\)$"),
     r"Set target alarm (\1)"),
    (re.compile(r"^az önce$"), "just now"),
    (re.compile(r"^(\d+) dk önce$"), r"\1 min ago"),
    (re.compile(r"^(\d+) sa önce$"), r"\1 h ago"),
    (re.compile(r"^dün (\d\d:\d\d)$"), r"yesterday \1"),
    (re.compile(r"^(\d+) haber$"), r"\1 news"),
    (re.compile(r"^(\d+) gün önce$"), r"\1 d ago"),
    (re.compile(r"^(.+) üzerine çıktı \(şimdi (.+)\)$"),
     r"\1 crossed above (now \2)"),
    (re.compile(r"^(.+) altına indi \(şimdi (.+)\)$"),
     r"\1 fell below (now \2)"),
    (re.compile(r"^(.+) günlük değişim (.+)$"),
     r"\1 daily change \2"),
    (re.compile(r"^(.+) maliyete göre kâr (.+)$"),
     r"\1 profit vs cost \2"),
    (re.compile(r"^(.+) maliyete göre zarar (.+)$"),
     r"\1 loss vs cost \2"),
    (re.compile(r"^Alarmlar (\d+) dakika susturuldu$"),
     r"Alarms muted for \1 minutes"),
    (re.compile(r"^(.+): açık$"), r"\1: open"),
    (re.compile(r"^(.+): kapalı$"), r"\1: closed"),
    (re.compile(r"^(.+): çoklu$"), r"\1: multi"),
    (re.compile(r"^(.+): PÖ$"), r"\1: PRE"),
    (re.compile(r"^(.+): PS$"), r"\1: POST"),
    (re.compile(r"^(.+) · (.+) · açık$"), r"\1 · \2 · open"),
    (re.compile(r"^(.+) · (.+) · kapalı$"), r"\1 · \2 · closed"),
    (re.compile(r"^bugün (.+)$"), r"today \1"),
    (re.compile(r"^(\d+) sembolde alarm$"), r"alarms on \1 symbols"),
    (re.compile(r"^Kaydedildi · (.+)$"), r"Saved · \1"),
    (re.compile(r"^(.+) kaldırıldı\.$"), r"\1 removed."),
    (re.compile(r"^(.+) eklendi\.$"), r"\1 added."),
    (re.compile(r"^(.+) eklendi \((.+) olarak bulundu\)\.$"),
     r"\1 added (resolved as \2)."),
    (re.compile(r"^(.+) doğrulanıyor…$"), r"Validating \1…"),
    (re.compile(r"^(.+) zaten listede\.$"), r"\1 is already in the list."),
    (re.compile(r"^(.+) bulunamadı\. BIST hissesiyse \.IS ekle "
                r"\(örn\. ASELS\.IS\)\.$"),
     r"\1 not found. For BIST add .IS (e.g. ASELS.IS)."),
    (re.compile(r"^(\d+) pozisyon bulundu: (\d+) yeni, (\d+) güncellenecek\.$"),
     r"\1 positions found: \2 new, \3 will be updated."),
    (re.compile(r"^(\d+) sembol takip listesine eklenecek: (.+)$"),
     r"\1 symbols will be added to the watchlist: \2"),
    (re.compile(r"^CSV içe aktarıldı: (\d+) pozisyon\.$"),
     r"CSV imported: \1 positions."),
    (re.compile(r"^… ve (\d+) satır daha$"), r"… and \1 more rows"),
    (re.compile(r"^Satır (\d+): eksik sütun$"),
     r"Row \1: missing column"),
    (re.compile(r"^Satır (\d+): geçersiz sembol$"),
     r"Row \1: invalid symbol"),
    (re.compile(r"^Satır (\d+): (.+) yineleniyor$"),
     r"Row \1: \2 is duplicated"),
    (re.compile(r"^Satır (\d+): (.+) için geçersiz adet$"),
     r"Row \1: invalid quantity for \2"),
    (re.compile(r"^Satır (\d+): (.+) için geçersiz ortalama$"),
     r"Row \1: invalid average for \2"),
    (re.compile(r"^Satır (\d+): (.+) için geçersiz hedef$"),
     r"Row \1: invalid target for \2"),
    (re.compile(r"^CSV çok uzun; ilk (\d+) veri satırı okundu$"),
     r"CSV too long; first \1 data rows read"),
    (re.compile(r"^(\d+) sembol (\d+) sembol sınırı nedeniyle alınmayacak: (.+)$"),
     r"\1 symbols will be skipped because of the \2-symbol limit: \3"),
    (re.compile(r"^(\d+) sembol, (\d+) pozisyon, (\d+) alarm yüklenecek\.$"),
     r"\1 symbols, \2 positions, \3 alarms will be restored."),
    (re.compile(r"^Endeksle karşılaştır \((.+)\)$"),
     r"Compare with index (\1)"),
    (re.compile(r"^Endeks \((.+)\)$"), r"Index (\1)"),
    (re.compile(r"^(.+) detay$"), r"\1 detail"),
    (re.compile(r"^(.+) SEC Röntgen$"), r"\1 SEC X-Ray"),
    (re.compile(r"^Temel veriler · (.+)$"), r"Fundamentals · \1"),
    (re.compile(r"^Sil: (.+)$"), r"Delete: \1"),
    (re.compile(r"^Hedef: (.+)$"), r"Target: \1"),
    (re.compile(r"^([↑↓]) hedef (.+)$"), r"\1 target \2"),
    (re.compile(r"^([↑↓]) maliyet (.+)$"), r"\1 cost \2"),
    (re.compile(r"^Not: (.+)$"), r"Note: \1"),
    (re.compile(r"^son kapanış (.+) \((.+)\)$"), r"last close \1 (\2)"),
    (re.compile(r"^Kor: (.+)$"), r"Corr: \1"),
    (re.compile(r"^PÖ ([▲▼].+)$"), r"PRE \1"),
    (re.compile(r"^PS ([▲▼].+)$"), r"POST \1"),
    (re.compile(r"^NQ PÖ ([▲▼].+)$"), r"NQ PRE \1"),
    (re.compile(r"^NQ PS ([▲▼].+)$"), r"NQ POST \1"),
    (re.compile(r"^SEC Röntgen · (.+)$"), r"SEC X-Ray · \1"),
    (re.compile(r"^(.+) / ay$"), r"\1 / mo"),
    (re.compile(r"^(.+) · Bilanço: (.+) · SEC EDGAR$"),
     r"\1 · Filing: \2 · SEC EDGAR"),
    (re.compile(r"^(.+) · (\d+) varlık · Kur (.+)$"), r"\1 · \2 assets · FX \3"),
    (re.compile(r"^(.+) · (\d+) varlık$"), r"\1 · \2 assets"),
    (re.compile(r"^PORTFÖY GEÇMİŞİ · (\d+)G \((\d+) kayıt\)$"),
     r"PORTFOLIO HISTORY · \1D (\2 pts)"),
    (re.compile(r"^PORTFÖY GEÇMİŞİ · TÜMÜ \((\d+) kayıt\)$"),
     r"PORTFOLIO HISTORY · ALL (\1 pts)"),
    (re.compile(r"^maliyet (.+)$"), r"cost \1"),
    (re.compile(r"^(\d+) dk$"), r"\1m"),
    (re.compile(r"^Özel tema hazır: (.+)$"), r"Custom theme ready: \1"),
    (re.compile(r"^Tema silindi: (.+)$"), r"Theme deleted: \1"),
    (re.compile(r"^Tema panodan yüklendi: (.+)$"), r"Theme loaded from clipboard: \1"),
    (re.compile(r"^bugün (\d+) istek(.*)$"), r"today \1 requests\2"),
    (re.compile(r"^(.+) alarmları kaldırıldı$"), r"\1 alarms cleared"),
    (re.compile(r"^(.+) kaldırıldı$"), r"\1 removed"),
    (re.compile(r"^(.+) geri alındı\.$"), r"\1 restored."),
    (re.compile(r"^Geçmiş \((.+)\): bu seviye 1 kez geçildi$"),
     r"History (\1): crossed 1 time"),
    (re.compile(r"^Geçmiş \((.+)\): bu seviye (\d+) kez geçildi$"),
     r"History (\1): crossed \2 times"),
    (re.compile(r"^Geçmiş \((.+)\): bu seviye henüz geçilmedi$"),
     r"History (\1): not crossed yet"),
    (re.compile(r"^(.+) seviyeleri temizlendi$"), r"\1 levels cleared"),
    (re.compile(r"^Bilanço (\d+)g$"), r"Earnings \1d"),
    (re.compile(r"^Ex-Div (\d+)g$"), r"Ex-Div \1d"),
]


def set_language(language: str) -> None:
    global _LANGUAGE
    _LANGUAGE = "en" if language == "en" else "tr"


def get_language() -> str:
    return _LANGUAGE


def tr(text):
    """Türkçe arayüz metnini seçili dile çevirir; veri değerlerine dokunmaz."""
    if _LANGUAGE != "en" or not isinstance(text, str) or not text:
        return text
    if "\n" in text:
        return "\n".join(tr(line) for line in text.split("\n"))
    hit = _DIRECT.get(text)
    if hit is not None:
        return hit
    for pattern, replacement in _PATTERNS:
        if pattern.match(text):
            return pattern.sub(replacement, text)
    return text


def install_tk_translation() -> None:
    """Tk widget/canvas metinlerini `tr()` üzerinden geçir (bir kez)."""
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True
    import tkinter as tk
    from tkinter import messagebox

    def wrap_init(cls):
        original = cls.__init__

        def init(self, *args, **kwargs):
            if "text" in kwargs:
                kwargs["text"] = tr(kwargs["text"])
            original(self, *args, **kwargs)

        cls.__init__ = init

    for cls in (tk.Label, tk.Button, tk.Checkbutton, tk.Radiobutton):
        wrap_init(cls)

    def wrap_configure(cls):
        for name in ("configure", "config"):
            original = getattr(cls, name)

            def make(original):
                def configure(self, *args, **kwargs):
                    if "text" in kwargs:
                        kwargs["text"] = tr(kwargs["text"])
                    return original(self, *args, **kwargs)

                return configure

            setattr(cls, name, make(original))

    for cls in (tk.Label, tk.Button, tk.Checkbutton, tk.Radiobutton):
        wrap_configure(cls)

    def wrap_menu(method_name):
        original = getattr(tk.Menu, method_name)

        def make(original):
            def method(self, *args, **kwargs):
                if "label" in kwargs:
                    kwargs["label"] = tr(kwargs["label"])
                return original(self, *args, **kwargs)

            return method

        setattr(tk.Menu, method_name, make(original))

    for name in ("add_command", "add_cascade", "add_checkbutton",
                 "add_radiobutton", "entryconfig", "entryconfigure"):
        wrap_menu(name)

    original_create_text = tk.Canvas.create_text

    def create_text(self, *args, **kwargs):
        if "text" in kwargs:
            kwargs["text"] = tr(kwargs["text"])
        return original_create_text(self, *args, **kwargs)

    tk.Canvas.create_text = create_text  # type: ignore[method-assign]

    for name in ("itemconfig", "itemconfigure"):
        original = getattr(tk.Canvas, name)

        def make(original):
            def itemconfig(self, *args, **kwargs):
                if "text" in kwargs:
                    kwargs["text"] = tr(kwargs["text"])
                return original(self, *args, **kwargs)

            return itemconfig

        setattr(tk.Canvas, name, make(original))

    original_title = tk.Wm.title

    def title(self, string=None):
        return original_title(self, tr(string) if string is not None else None)

    tk.Tk.title = title
    tk.Toplevel.title = title

    def wrap_box(name):
        original = getattr(messagebox, name)

        def box(*args, **kwargs):
            if len(args) >= 2:
                args = (tr(args[0]), tr(args[1])) + args[2:]
            elif "message" in kwargs:
                kwargs["message"] = tr(kwargs["message"])
            return original(*args, **kwargs)

        setattr(messagebox, name, box)

    for name in ("showinfo", "showwarning", "showerror", "askyesno"):
        wrap_box(name)
