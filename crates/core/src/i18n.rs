//! TR / EN localization matching `tauri/src/i18n.ts`.
//! Default language is Turkish (`"tr"`); `"en"` translates known strings and patterns.

/// Returns `true` when `lang` selects English.
pub fn is_en(lang: &str) -> bool {
    lang.trim().eq_ignore_ascii_case("en")
}

/// Translates a Turkish source key into English when `lang == "en"`.
/// Returns `key` unchanged for Turkish, empty strings, or unknown keys.
pub fn tr(lang: &str, key: &str) -> String {
    if !is_en(lang) || key.is_empty() {
        return key.to_string();
    }
    if key.contains('\n') {
        return key
            .split('\n')
            .map(tr_line)
            .collect::<Vec<_>>()
            .join("\n");
    }
    tr_line(key)
}

fn tr_line(text: &str) -> String {
    if let Some(hit) = lookup_direct(text) {
        return hit.to_string();
    }
    if let Some(pat) = translate_pattern(text) {
        return pat;
    }
    text.to_string()
}

fn lookup_direct(key: &str) -> Option<&'static str> {
    let v = match key {
        "TAKİP LİSTESİ" => "WATCHLIST",
        "Portföy" => "Portfolio",
        "son güncelleme" => "last update",
        "önbellek" => "cached",
        "Son veri" => "Last data",
        "son veri" => "last data",
        "çevrimdışı" => "offline",
        "yükleniyor…" => "loading…",
        "güncelleniyor…" => "updating…",
        "adet gir" => "enter qty",
        "farklı para birimi" => "mixed currency",
        "Ayarlar…" => "Settings…",
        "Ayarlar" => "Settings",
        "Sembol ekle / çıkar…" => "Add / remove symbols…",
        "Sembol ekle / çıkar" => "Add / remove symbols",
        "Gruplar…" => "Groups…",
        "Gruplar" => "Groups",
        "Portföy…" => "Portfolio…",
        "Alarmlar…" => "Alarms…",
        "Alarmlar" => "Alarms",
        "Alarmları 1 saat sustur" => "Mute alarms for 1 hour",
        "Alarm susturmayı kaldır" => "Unmute alarms",
        "Odak modu" => "Focus mode",
        "Grup" => "Group",
        "Tümü" => "All",
        "Hızlı çıkar" => "Quick remove",
        "Sıralama" => "Sort",
        "Elle" => "Manual",
        "Değişim %" => "Change %",
        "Sembol" => "Symbol",
        "Portföy değeri" => "Portfolio value",
        "Yenile" => "Refresh",
        "Gizle" => "Hide",
        "Çıkış" => "Quit",
        "Göster / Gizle" => "Show / Hide",
        "Semboller…" => "Symbols…",
        "Semboller" => "Symbols",
        "Yukarı taşı" => "Move up",
        "Aşağı taşı" => "Move down",
        "Sembolü kopyala" => "Copy symbol",
        "Fiyatı kopyala" => "Copy price",
        "Yahoo Finance'te aç" => "Open in Yahoo Finance",
        "HABERLER" => "NEWS",
        "HABER" => "NEWS",
        "Haberler" => "News",
        "haberler yükleniyor…" => "loading news…",
        "haber bulunamadı" => "no news found",
        "haber yok" => "no news",
        "tekrar dene" => "retry",
        "Haberleri göster" => "Show news",
        "Haber tarafı" => "News side",
        "Sadece şirket haberleri" => "Company news only",
        "Haber yoğunluğu" => "News density",
        "Rahat" => "Comfortable",
        "Sağ" => "Right",
        "Sol" => "Left",
        "Listeden çıkar" => "Remove from list",
        "Sadece bunu göster" => "Show only this",
        "Odak modundan çık" => "Exit focus mode",
        "Hedef fiyata alarm kur" => "Set target alarm",
        "Gün aralığı" => "Day range",
        "Açılış" => "Open",
        "Önceki kapanış" => "Previous close",
        "Hacim" => "Volume",
        "52 hafta" => "52 week",
        "gün içi" => "intraday",
        "şimdi" => "now",
        "1G" => "1D",
        "1H" => "1W",
        "1A" => "1M",
        "1Y" => "1Y",
        "7G" => "7D",
        "30G" => "30D",
        "90G" => "90D",
        "Pasta" => "Donut",
        "Çubuk" => "Bar",
        "Treemap" => "Treemap",
        "Oto" => "Auto",
        "mum" => "candles",
        "çizgi" => "line",
        "veri yok" => "no data",
        "grafik yüklenemedi" => "chart unavailable",
        "hedef" => "target",
        "maliyet" => "cost",
        "kapalı" => "closed",
        "açık" => "open",
        "çoklu" => "multi",
        "24s" => "24/7",
        "PÖ" => "PRE",
        "PS" => "POST",
        "PÖ/PS" => "PRE/POST",
        "GÖRÜNÜM" => "APPEARANCE",
        "VERİ" => "DATA",
        "DAVRANIŞ" => "BEHAVIOR",
        "GELİŞMİŞ" => "ADVANCED",
        "Tema" => "Theme",
        "Gece" => "Night",
        "Slate" => "Slate",
        "Grafit" => "Graphite",
        "Açık" => "Light",
        "Kontrast" => "High contrast",
        "Neon" => "Neon",
        "Siber" => "Cyber",
        "Synth" => "Synth",
        "Blade" => "Blade",
        "Normal" => "Normal",
        "Kompakt" => "Compact",
        "güncelleniyor" => "updating",
        "az önce" => "just now",
        "Dil / Language" => "Language",
        "Opaklık" => "Opacity",
        "Yoğunluk" => "Density",
        "Her zaman üstte" => "Always on top",
        "Konumu sıfırla" => "Reset position",
        "Piyasa açıkken" => "Market open",
        "Piyasa kapalıyken" => "Market closed",
        "Yenileme aralığı" => "Refresh interval",
        "Piyasa kapalıyken durdur" => "Pause when closed",
        "Gece isteğini durdur" => "Pause requests at night",
        "Piyasa öncesi/sonrası" => "Pre/post market",
        "Kapatınca tepsiye gizle" => "Hide to tray on close",
        "Kapat" => "Close",
        "Kaydet" => "Save",
        "Ekle" => "Add",
        "Sıfırla" => "Reset",
        "İptal" => "Cancel",
        "Sil" => "Delete",
        "TOPLAM DEĞER" => "TOTAL VALUE",
        "MALİYET" => "COST",
        "K/Z" => "P/L",
        "ADET" => "QTY",
        "ORTALAMA" => "AVERAGE",
        "DEĞER" => "VALUE",
        "SEMBOL · HEDEF · NOT" => "SYMBOL · TARGET · NOTE",
        "Günlük değişim" => "Day change",
        "Kartta maliyeti göster" => "Show cost on card",
        "Portföy miktarını gizle" => "Hide portfolio amount",
        "Portföy boş." => "Portfolio empty.",
        "Adet, maliyet, hedef ve not gir; boş adet satırı siler." => {
            "Enter qty, cost, target and note; empty qty removes the row."
        }
        "ALARMLAR" => "ALARMS",
        "ÜSTÜNDE" => "ABOVE",
        "ALTINDA" => "BELOW",
        "DEĞİŞİM %" => "CHANGE %",
        "KÂR %" => "PROFIT %",
        "ZARAR %" => "LOSS %",
        "Sessiz saat" => "Quiet hours",
        "Son alarmlar" => "Recent alarms",
        "Alarmları düzenle…" => "Edit alarms…",
        "Alarmları kaldır" => "Clear alarms",
        "Fiyat girerek alarm kur…" => "Set alarm by price…",
        "ALARM FİYATI" => "ALARM PRICE",
        "Alarm fiyatı" => "Alarm price",
        "Üstünde alarm kur" => "Set alarm above",
        "Altında alarm kur" => "Set alarm below",
        "üst alarm" => "upper alarm",
        "alt alarm" => "lower alarm",
        "SEMBOL GRUPLARI" => "SYMBOL GROUPS",
        "Takip listesi" => "Watchlist",
        "Takip listesi boş." => "Watchlist is empty.",
        "Sağ tık → Sembol ekle ile başla." => "Right-click → Add symbol to start.",
        "Mini heatmap" => "Mini heatmap",
        "Büyük metin" => "Large text",
        "Korelasyon matrisi…" => "Correlation matrix…",
        "Korelasyon matrisi" => "Correlation matrix",
        "Gün içi getiri korelasyonu" => "Intraday return correlation",
        "Mevcut grafik serileriyle yerel hesap; ek API isteği yok." => {
            "Calculated locally from cached chart series; no extra API requests."
        }
        "Matris için en az iki sembol gerekli." => {
            "At least two symbols are required for the matrix."
        }
        "Satır rengi" => "Row color",
        "Etiket/grup…" => "Label/group…",
        "Otomatik" => "Automatic",
        "Mavi" => "Blue",
        "Turkuaz" => "Turquoise",
        "Pembe" => "Pink",
        "Yeşil" => "Green",
        "Mor" => "Purple",
        "Kor:" => "Corr:",
        "Ticker modu" => "Ticker mode",
        "Yenileme profili" => "Refresh profile",
        "Sakin" => "Calm",
        "Aktif" => "Active",
        "Listeler" => "Watchlists",
        "Geçerli listeyi kaydet…" => "Save current list…",
        "Liste kaydet" => "Save list",
        "Liste adı" => "List name",
        "Portföy dağılımı…" => "Portfolio allocation…",
        "Portföy dağılımı" => "Portfolio allocation",
        "Ses" => "Sound",
        "CSV içe aktar" => "Import CSV",
        "CSV dışa aktar" => "Export CSV",
        "Yedek" => "Backup",
        "Yedekle / geri yükle" => "Backup / restore",
        "Yedekle" => "Back up",
        "Geri yükle" => "Restore",
        "Nakit/Hareket…" => "Cash/Activity…",
        "Nakit ve hareketler" => "Cash and activity",
        "NAKİT" => "CASH",
        "+ Nakit satırı" => "+ Cash row",
        "TEMETTÜ / REALİZE K-Z EKLE" => "ADD DIVIDEND / REALIZED P/L",
        "Temettü" => "Dividend",
        "Realize K/Z" => "Realized P/L",
        "HAREKETLER" => "ACTIVITY",
        "Henüz nakit veya hareket yok." => "No cash or activity yet.",
        "Temel veriler…" => "Fundamentals…",
        "Temel veriler" => "Fundamentals",
        "F/K" => "P/E",
        "İleri F/K" => "Forward P/E",
        "Piyasa değeri" => "Market cap",
        "Temettü verimi" => "Dividend yield",
        "Sektör" => "Sector",
        "Endüstri" => "Industry",
        "Temel veri alınamadı; Yahoo bu sembol/oturum için veri vermedi." => {
            "Fundamentals unavailable; Yahoo returned no data for this symbol/session."
        }
        "Kaynak Yahoo Finance · önbellek 6 saat" => "Source Yahoo Finance · 6-hour cache",
        "Grafiği sıfırla" => "Reset chart",
        "Karşılaştırma hedefi" => "Comparison target",
        "Log ölçek" => "Log scale",
        "Seans bantları" => "Session bands",
        "RSI paneli" => "RSI panel",
        "MACD paneli" => "MACD panel",
        "Pozisyonlar…" => "Positions…",
        "Dağılım…" => "Allocation…",
        "Miktarı gizle" => "Hide amount",
        "Portföy pozisyonları" => "Portfolio positions",
        "KOMUT PALETİ" => "COMMAND PALETTE",
        "Makro şerit" => "Macro strip",
        "SPY · QQQ · VIX · USD/TRY tek satır özeti" => {
            "Single-line SPY · QQQ · VIX · USD/TRY summary"
        }
        "Para birimleri ayrı normalize edilir; dilim veya satır üzerine gelerek incele." => {
            "Currencies normalized separately; hover any slice or row to inspect."
        }
        "Palet" => "Palette",
        "GRUPLAR" => "GROUPS",
        "PORTFÖY GEÇMİŞİ" => "PORTFOLIO HISTORY",
        "TÜMÜ" => "ALL",
        "Değer" => "Value",
        "Getiri %" => "Return %",
        "Dolgu" => "Fill",
        "Maliyet" => "Cost",
        "PİYASA DEĞERİ" => "MARKET CAP",
        "TEMETTÜ" => "DIVIDEND",
        "Portföy gizliliği" => "Portfolio privacy",
        "SEC Röntgen" => "SEC X-Ray",
        "SEC Röntgen…" => "SEC X-Ray…",
        "Resmi SEC EDGAR verisi · yalnızca açıldığında istenir, 24 saat önbelleklenir." => {
            "Official SEC EDGAR data · fetched on demand, cached 24h."
        }
        "NAKİT / BORÇ" => "CASH / DEBT",
        "1Y SEYRELTME" => "1Y DILUTION",
        "Aylık nakit akışı" => "Monthly cash flow",
        "SON SEC BİLDİRİMLERİ" => "RECENT SEC FILINGS",
        "EDGAR'da aç ↗" => "Open EDGAR ↗",
        "Nakit üretiyor" => "Cash positive",
        "Temiz (0)" => "Clean (0)",
        "SEC EDGAR sorgulanıyor…" => "Querying SEC EDGAR…",
        "SEC Röntgen yalnızca ABD borsasındaki şirketler için geçerlidir." => {
            "SEC X-Ray is available for US-listed companies only."
        }
        "SEC EDGAR kaydı bulunamadı (ETF veya yabancı kod olabilir)." => {
            "No SEC EDGAR record found (may be an ETF or foreign ticker)."
        }
        "SEC EDGAR verisi alınamadı; biraz sonra yeniden dene." => {
            "Could not fetch SEC EDGAR data; try again shortly."
        }
        "Kopyala" => "Copy",
        "Özet panoya kopyalandı." => "Summary copied to clipboard.",
        "Kritik 8-K (90g)" => "Critical 8-K (90d)",
        "S-3 / 424B (180g)" => "S-3 / 424B (180d)",
        "Insider (90g)" => "Insider (90d)",
        "SON 4 ÇEYREK TRENDİ" => "LAST 4 QUARTERS TREND",
        "Nakit" => "Cash",
        "Hisse" => "Shares",
        "Yeterli veri yok" => "Not enough data",
        "Son 1 yılda özet bildirim yok." => "No summary filings in the last 1 year.",
        "Tema & Düzen Stüdyosu" => "Theme & Layout Studio",
        "Tema & Düzen Stüdyosu…" => "Theme & Layout Studio…",
        "Stüdyo…" => "Studio…",
        "Değişiklikler widget üzerinde canlı önizlenir · Esc iptal eder." => {
            "Changes preview live on the widget · Esc reverts."
        }
        "Düzen" => "Layout",
        "TEMA ŞABLONU" => "THEME PRESET",
        "Tema olarak kaydet" => "Save as theme",
        "JSON Kopyala" => "Copy JSON",
        "JSON Yapıştır" => "Paste JSON",
        "ANA RENKLER (DİĞER 14 TON OTOMATİK TÜRETİLİR)" => {
            "SEED COLORS (14 DERIVED TOKENS AUTO-GENERATED)"
        }
        "Arka plan" => "Background",
        "Metin" => "Text",
        "Vurgu" => "Accent",
        "Yükseliş" => "Up / Gain",
        "Düşüş" => "Down / Loss",
        "Uyarı" => "Warning",
        "▸ Gelişmiş (tüm 20 token)" => "▸ Advanced (all 20 tokens)",
        "▾ Gelişmiş (tüm 20 token)" => "▾ Advanced (all 20 tokens)",
        "Otomatiğe dön" => "Reset derived",
        "HAZIR DÜZENLER" => "LAYOUT PRESETS",
        "Klasik" => "Classic",
        "Minimal" => "Minimal",
        "Trader" => "Trader",
        "SATIR ÖĞELERİ" => "ROW ELEMENTS",
        "Sol renk şeridi" => "Left color stripe",
        "Sparkline grafiği" => "Sparkline chart",
        "Mini hacim" => "Mini volume bars",
        "Şirket adı" => "Company name",
        "Satır K/Z %" => "Row P/L %",
        "Portföy alt şeridi" => "Portfolio footer bar",
        "BOYUT VE STİL" => "SIZE & STYLE",
        "Kart genişliği" => "Card width",
        "Köşe yuvarlaklığı" => "Corner radius",
        "Değişim rozeti" => "Change badge",
        "Hap" => "Pill",
        "Köşeli" => "Square",
        "Sade" => "Minimal",
        "TİPOGRAFİ" => "TYPOGRAPHY",
        "Arayüz fontu" => "UI font",
        "Fiyat fontu (mono)" => "Price font (mono)",
        "Varsayılan" => "Default",
        "Uygula ve Kaydet" => "Apply & Save",
        "PALET ÇIKAR" => "EXTRACT PALETTE",
        "Duvar kağıdımdan" => "From wallpaper",
        "Görselden…" => "From image…",
        "Alan: ağırlık · Renk: günlük değişim %" => "Area: weight · Color: daily change %",
        "Alan: ağırlık · Renk: K/Z %" => "Area: weight · Color: P/L %",
        "Geri Al" => "Undo",
        "Neler yeni?" => "What's new?",
        "Bu sürümde öne çıkan yenilikler." => "Highlights in this release.",
        "Anladım" => "Got it",
        "Klavye kısayolları" => "Keyboard shortcuts",
        "Klavye kısayolları…" => "Keyboard shortcuts…",
        "Hızlı gezinme, grafik ölçümü ve pencere kontrolleri." => {
            "Quick navigation, chart measure and window controls."
        }
        "Kısayol ara… (Esc ile kapat)" => "Filter shortcuts… (Esc to close)",
        "Eşleşen kısayol bulunamadı." => "No matching shortcuts found.",
        "GENEL" => "GENERAL",
        "KART VE LİSTE" => "CARD & LIST",
        "DETAY VE GRAFİK" => "DETAIL & CHART",
        "STÜDYO VE DİYALOGLAR" => "STUDIO & DIALOGS",
        "Widget'ı göster / gizle (genel)" => "Show / hide widget (global)",
        "Komut paleti" => "Command palette",
        "Fiyatları şimdi yenile" => "Refresh prices now",
        "Büyük yazı tipi (erişilebilirlik)" => "Large text (accessibility)",
        "Aramayı veya açık pencereyi kapat" => "Close search or active dialog",
        "Sembollerde hızlı arama" => "Quick filter symbols",
        "Satırlar arasında gezin" => "Navigate rows",
        "Seçili sembolün detayını aç" => "Open detail for selected symbol",
        "Mini heatmap şeridini aç / kapat" => "Toggle mini heatmap strip",
        "Kayan ticker modunu aç / kapat" => "Toggle scrolling ticker mode",
        "Sekme şeridinde liste / grup değiştir" => "Switch watchlist / group tab",
        "Grafikte iki nokta arası getiri ölç" => {
            "Measure price & % change between two points"
        }
        "Alarm veya fiyat seviyesini dikey sürükle" => {
            "Drag alarm or price level vertically"
        }
        "Sekme şeridi" => "Tab strip",
        "Kapalı" => "Off",
        "Ayrı" => "Separate",
        "Günlük %" => "Daily %",
        "K/Z %" => "P/L %",
        "kur yok" => "no FX",
        "Baz para birimi" => "Base currency",
        "Yaklaşan olaylar" => "Upcoming catalysts",
        "Yaklaşan olaylar…" => "Upcoming catalysts…",
        "Bilanço ve temettü (Ex-Div) takvimi · yalnızca açıldığında sorgulanır." => {
            "Earnings & ex-dividend calendar · fetched only when opened."
        }
        "BU HAFTA" => "THIS WEEK",
        "BU AY" => "THIS MONTH",
        "SONRASI" => "LATER",
        "Sonraki bilanço" => "Next earnings",
        "Ex-Div tarihi" => "Ex-Div date",
        "Bilanço" => "Earnings",
        "Temettü (Ex-Div)" => "Dividend (Ex-Div)",
        "Bugün" => "Today",
        "Yarın" => "Tomorrow",
        "Dün" => "Yesterday",
        "Yaklaşan bilanço veya temettü olayı bulunamadı." => {
            "No upcoming earnings or dividend events found."
        }
        "Olaylar sorgulanıyor…" => "Fetching events…",
        "Kaynak Yahoo Finance · önbellek 12 saat" => "Source Yahoo Finance · 12-hour cache",
        "Fiyat seviyesi / not çiz…" => "Draw price level / note…",
        "Fiyat seviyesi" => "Price level",
        "Seviyeleri temizle" => "Clear levels",
        "Destek" => "Support",
        "Direnç" => "Resistance",
        "Giriş" => "Entry",
        "Not" => "Note",
        "Etiket" => "Label",
        "Renk" => "Color",
        "Sembol, tema, liste veya komut ara…" => {
            "Search symbols, themes, watchlists or actions…"
        }
        "Sembol filtrele…" => "Filter symbols…",
        "Ticker yazıp Enter'a bas (örn. AAPL, ASELS.IS)" => {
            "Type ticker and press Enter (e.g. AAPL, ASELS.IS)"
        }
        "Fiyatı bilinen pozisyon yok." => "No positions with known prices.",
        "Kenara yapış" => "Snap to edge",
        _ => return None,
    };
    Some(v)
}

fn is_digits(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit())
}

fn is_decimal(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit() || b == b'.')
}

fn strip_both<'a>(s: &'a str, prefix: &str, suffix: &str) -> Option<&'a str> {
    s.strip_prefix(prefix)?.strip_suffix(suffix)
}

fn translate_pattern(text: &str) -> Option<String> {
    // son güncelleme ...
    if text == "son güncelleme az önce" {
        return Some("last update just now".to_string());
    }
    if let Some(n) = strip_both(text, "son güncelleme ", " dk önce") {
        if is_digits(n) {
            return Some(format!("last update {n} min ago"));
        }
    }
    if let Some(n) = strip_both(text, "son güncelleme ", " sa önce") {
        if is_digits(n) {
            return Some(format!("last update {n} h ago"));
        }
    }
    if let Some(n) = strip_both(text, "son güncelleme ", " gün önce") {
        if is_digits(n) {
            return Some(format!("last update {n} d ago"));
        }
    }
    if let Some(rest) = text.strip_prefix("son güncelleme ") {
        if !rest.is_empty() {
            return Some(format!("last update {rest}"));
        }
    }

    // önbellek · ...
    if text == "önbellek · az önce" {
        return Some("cached · just now".to_string());
    }
    if let Some(n) = strip_both(text, "önbellek · ", " dk önce") {
        if is_digits(n) {
            return Some(format!("cached · {n} min ago"));
        }
    }

    // Relative age patterns
    if let Some(n) = text.strip_suffix(" dk önce") {
        if is_digits(n) {
            return Some(format!("{n} min ago"));
        }
    }
    if let Some(n) = text.strip_suffix(" sa önce") {
        if is_digits(n) {
            return Some(format!("{n} h ago"));
        }
    }
    if let Some(n) = text.strip_suffix(" gün önce") {
        if is_digits(n) {
            return Some(format!("{n} d ago"));
        }
    }
    if let Some(n) = text.strip_suffix(" haber") {
        if is_digits(n) {
            return Some(format!("{n} news"));
        }
    }

    // Simple prefixes
    for (p_tr, p_en) in [
        ("Grup: ", "Group: "),
        ("Liste: ", "Watchlist: "),
        ("Kor: ", "Corr: "),
        ("SEC Röntgen · ", "SEC X-Ray · "),
        ("Temel veriler · ", "Fundamentals · "),
        ("Üstünde alarm kur · ", "Set alarm above · "),
        ("Altında alarm kur · ", "Set alarm below · "),
    ] {
        if let Some(rest) = text.strip_prefix(p_tr) {
            if !rest.is_empty() {
                return Some(format!("{p_en}{rest}"));
            }
        }
    }

    // son kapanış X (Y)
    if let Some(inner) = strip_both(text, "son kapanış ", ")") {
        if let Some((a, b)) = inner.rsplit_once(" (") {
            if !a.is_empty() && !b.is_empty() {
                return Some(format!("last close {a} ({b})"));
            }
        }
    }

    // ↑/↓ hedef|maliyet X
    for arrow in ['↑', '↓'] {
        let hedef_pfx = format!("{arrow} hedef ");
        if let Some(rest) = text.strip_prefix(&hedef_pfx) {
            if !rest.is_empty() {
                return Some(format!("{arrow} target {rest}"));
            }
        }
        let mal_pfx = format!("{arrow} maliyet ");
        if let Some(rest) = text.strip_prefix(&mal_pfx) {
            if !rest.is_empty() {
                return Some(format!("{arrow} cost {rest}"));
            }
        }
    }

    // PÖ/PS ▲/▼...
    if let Some(rest) = text.strip_prefix("PÖ ") {
        if rest.starts_with('▲') || rest.starts_with('▼') {
            return Some(format!("PRE {rest}"));
        }
    }
    if let Some(rest) = text.strip_prefix("PS ") {
        if rest.starts_with('▲') || rest.starts_with('▼') {
            return Some(format!("POST {rest}"));
        }
    }

    // Removal / clear suffixes
    if let Some(s) = text.strip_suffix(" alarmları kaldırıldı") {
        if !s.is_empty() {
            return Some(format!("{s} alarms cleared"));
        }
    }
    if let Some(s) = text.strip_suffix(" seviyeleri temizlendi") {
        if !s.is_empty() {
            return Some(format!("{s} levels cleared"));
        }
    }
    if let Some(s) = text.strip_suffix(" kaldırıldı") {
        if !s.is_empty() {
            return Some(format!("{s} removed"));
        }
    }

    // Alarm hit history preview
    if let Some(inner) = strip_both(text, "Geçmiş (", "): bu seviye henüz geçilmedi") {
        if !inner.is_empty() {
            return Some(format!("History ({inner}): not crossed yet"));
        }
    }
    if let Some(inner) = strip_both(text, "Geçmiş (", "): bu seviye 1 kez geçildi") {
        if !inner.is_empty() {
            return Some(format!("History ({inner}): crossed 1 time"));
        }
    }
    if let Some(rest) = strip_both(text, "Geçmiş (", " kez geçildi") {
        if let Some((tf, cnt)) = rest.rsplit_once("): bu seviye ") {
            if !tf.is_empty() && is_digits(cnt) {
                return Some(format!("History ({tf}): crossed {cnt} times"));
            }
        }
    }

    // Contrast ratio strings
    if let Some(rest) = text.strip_prefix("Kontrast ") {
        if let Some((num, lvl)) = rest.split_once(":1 · ") {
            if is_decimal(num) && !lvl.is_empty() {
                return Some(format!("Contrast {num}:1 · {lvl}"));
            }
        }
    }
    if let Some(num) = strip_both(text, "⚠ Düşük kontrast ", ":1") {
        if is_decimal(num) {
            return Some(format!("⚠ Low contrast {num}:1"));
        }
    }

    // Portfolio summary badge lines
    if let Some(rest) = text.strip_suffix(" varlık") {
        if let Some((left, count)) = rest.rsplit_once(" · ") {
            if is_digits(count) {
                return Some(format!("{left} · {count} assets"));
            }
        }
    }
    if let Some((left, fx)) = text.rsplit_once(" · Kur ") {
        if let Some(rest) = left.strip_suffix(" varlık") {
            if let Some((head, count)) = rest.rsplit_once(" · ") {
                if is_digits(count) && !fx.is_empty() {
                    return Some(format!("{head} · {count} assets · FX {fx}"));
                }
            }
        }
    }

    // Compare with index
    if let Some(idx) = strip_both(text, "Endeksle karşılaştır (", ")") {
        if !idx.is_empty() {
            return Some(format!("Compare with index ({idx})"));
        }
    }

    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn direct_and_pattern_translations() {
        assert_eq!(tr("tr", "TAKİP LİSTESİ"), "TAKİP LİSTESİ");
        assert_eq!(tr("en", "TAKİP LİSTESİ"), "WATCHLIST");
        assert_eq!(tr("en", "Portföy"), "Portfolio");
        assert_eq!(tr("en", "Bilanço"), "Earnings");
        assert_eq!(tr("en", "son güncelleme 5 dk önce"), "last update 5 min ago");
        assert_eq!(tr("en", "3 sa önce"), "3 h ago");
        assert_eq!(tr("en", "AAPL kaldırıldı"), "AAPL removed");
        assert_eq!(
            tr("en", "Geçmiş (1A): bu seviye 4 kez geçildi"),
            "History (1A): crossed 4 times"
        );
        assert_eq!(
            tr("en", "Kontrast 12.34:1 · AAA"),
            "Contrast 12.34:1 · AAA"
        );
        assert_eq!(tr("en", "PÖ ▲+1.2%"), "PRE ▲+1.2%");
        assert_eq!(tr("en", "Portföy\nAyarlar"), "Portfolio\nSettings");
        assert_eq!(tr("en", "unknown key"), "unknown key");
    }
}
