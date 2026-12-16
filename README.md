# StockWidget

Windows'ta köşede duran, her zaman üstte kalan küçük bir hisse takip widget'ı.
Python + Tkinter; veri Yahoo Finance'in ücretsiz chart endpoint'inden gelir,
Yahoo hatasında Nasdaq'ın anahtarsız verisi (gerçek zamanlı ya da gecikmeli)
devreye girer — API anahtarı, hesap, abonelik gerekmez. Arayüz Türkçe/English.

<p align="center">
  <img src="docs/demo.gif" width="880" alt="Demo: komut paleti, detay paneli, mum grafiği ve haberler">
</p>

## English

A small always-on-top stock ticker that sits in the corner of your Windows
desktop. Python + Tkinter; data comes from Yahoo Finance's free chart endpoint,
with an automatic keyless Nasdaq fallback — no API key, account or
subscription. UI in Turkish/English.

**[Download](https://github.com/ArifKemal/StockWidget/releases/latest)** —
grab `StockWidget-<version>.exe`, double-click, done. No install needed.
Windows 10/11 64-bit. Press **Ctrl+Alt+S** anywhere to show/hide.

Prefer a package manager? Scoop works today:

```
scoop bucket add stockwidget https://github.com/ArifKemal/StockWidget
scoop install stockwidget
```

Winget is pending review in winget-pkgs — once accepted:
`winget install ArifKemal.StockWidget`

Highlights:

- **Compact card:** price, daily change, sparkline, pre/post-market badges;
  drag to move, right-click for everything else.
- **Detail panel:** 1D/1W/1M/1Y line or candle charts with volume,
  dividend/split markers, drag-to-zoom, log scale, SMA20, intraday VWAP curve,
  US pre/post-market session bands, optional Wilder RSI & MACD oscillator
  sub-panels, benchmark overlay (SPY / XU100), symbol comparison, technical
  strip (RSI/MACD/VWAP/ATR), range bars with open/prev-close/cost/target ticks,
  and a news rail — all computed locally, no extra API cost.
- **Portfolio tracking:** positions with cost basis, targets, notes, cash
  balances, dividends and realized P/L ledger, per-currency totals, CSV
  import/export, allocation charts, correlation matrix, full JSON backup.
- **Alarms:** price, daily-change and P/L alarms with quiet hours, snooze,
  volume-spike, RSI and SMA-cross conditions; tray notifications.
- **Markets:** US (with pre/post market), BIST (Istanbul) and 24/7 crypto
  profiles; holiday calendars and session-aware refresh pacing.
- **Nice extras:** ticker tape mode (Ctrl+T), command palette (Ctrl+K),
  instant search (Ctrl+F), heatmap tiles, 9 themes (including 4 cyberpunk
  palettes: Neon, Cyber, Synth, Blade), opacity, compact density,
  multi-monitor edge docking, global hotkey, single instance.
- **Polite by design:** one HTTP request per symbol per cycle, exponential
  backoff, 429-aware pacing, refresh profiles; roughly 300 requests/day for
  5 symbols. Delayed data — not investment advice.

MIT licensed. Turkish documentation continues below.

---

## İndir

| Dosya | Ne zaman |
|---|---|
| **`StockWidget-<sürüm>.exe`** | **Önerilen.** İndir, çift tıkla, çalışır. Kurulum yok. |
| `StockWidget-<sürüm>-setup.exe` | Kısayol, otomatik başlatma ve kaldırma girişi istersen. |
| `StockWidget-<sürüm>-portable.zip` | Tek dosya antivirüs tarafından engellenirse (yedek). |

[Releases](https://github.com/ArifKemal/StockWidget/releases/latest) sayfasından
indir. 64-bit Windows 10/11 hedeflenir.

Paket yöneticisi tercih edersen — Scoop bugün çalışıyor:

```
scoop bucket add stockwidget https://github.com/ArifKemal/StockWidget
scoop install stockwidget
```

Winget ise winget-pkgs incelemesinde — kabul edilince:
`winget install ArifKemal.StockWidget`

> **SmartScreen:** Dosyalar kod imzalı değil. "Windows korumalı bilgisayarınızı
> korudu" derse **Ek bilgi → Yine de çalıştır** deyin. Kendiniz derlerseniz uyarı
> çıkmaz; imzalama durumu: [docs/imzalama.md](docs/imzalama.md).

## Hızlı başlangıç

1. Exe'yi çalıştır. İlk açılış birkaç saniye sürebilir (tek dosya geçici klasöre açılır).
2. Widget sağ üstte belirir. **Ctrl+Alt+S** her yerden gösterir/gizler.
3. Sağ tık menüsünden sembol, portföy, alarm, sıralama, ayarlar ve çıkış işlemleri yapılır.

Ayarlar ve log `%APPDATA%\StockWidget` altında tutulur. Ayarların exe'nin yanında
kalmasını istersen:

```powershell
$env:SW_DATA_DIR = "$PWD\veri"
.\StockWidget-1.6.0.exe
```

## Özellikler

- **Kart:** fiyat, günlük değişim, şirket adı ve mini grafik. PÖ/PS rozeti
  grafikle aynı fiyatı gösterir ve değişimi son normal seans kapanışına göre
  hesaplar; açılışta son fiyatlar önbellekten anında gelir.
- **Detay paneli:** **1G / 1H / 1A / 1Y**, çizgi/mum, hacim ve sağ fiyat ekseni,
  temettü/bölünme işaretleri, hedef/maliyet çizgileri; **sürükleyerek
  yakınlaştırma**, çift tıkla sıfırlama; sağ tık menüsünde **log ölçek, SMA20 ve
  endeks karşılaştırması** (ABD: SPY, BIST: XU100.IS); **Esc** ya da **✕**
  kapatır. Pencere yalnız başlıktan taşınır. **Haberler** paneli sağda veya
  solda açılabilir; ilk haber öne çıkar, kaynak rozeti ve göreli saat gösterir,
  şirket adına göre arar, isteğe bağlı yalnız şirket haberleri ve kompakt
  yoğunluk sunar; daraltılabilir. 5 güncel başlık, başlık tarayıcıda açılır.
  Ayarlardan kapatılabilir; 30 dk önbellek, manuel yenilemede 5 dk bekleme
  vardır. Sağ tık → **Temel veriler…** F/K, ileri F/K, piyasa değeri, temettü
  verimi, beta, sektör ve endüstriyi gösterir; istek yalnızca panel açıldığında
  yapılır ve 6 saat önbelleklenir.
- **Portföy:** değer, günlük değişim ve pozisyon K/Z; hedef fiyat, not, maliyet,
  pozisyon başına para birimi, nakit bakiyeleri, temettü ve realize K/Z defteri,
  para birimi başına ayrı toplamlar, **CSV içe/dışa aktarma** ve yerel portföy
  geçmişi grafiği. Kur çevirisi yapılmaz; karışık para birimleri ayrı kovada
  raporlanır. PÖ/PS açıkken değer, günlük değişim ve K/Z seans dışı fiyatı izler.
  Karttaki göz düğmesi portföy tutarını gizler; yüzdeler görünür kalır.
- **Yedekleme:** Ayarlar üzerinden tam kullanıcı verisi JSON olarak dışa aktarılır
  ve doğrulanarak geri yüklenir. Semboller, gruplar, listeler, portföy, nakit,
  temettü/realize kayıtları, alarmlar, portföy/alarm geçmişi ve API sayaçları
  taşınır; geçici fiyat önbelleği taşınmaz. Geri yüklemeden önce mevcut durumun
  güvenlik kopyası alınır.
- **Alarm ve düzen:** fiyat, günlük değişim ve maliyete göre kâr/zarar alarmı;
  detay grafiğinde sağ tıkla seviyeden veya **fiyat girerek** alarm (grafik
  aralığı dışındaki seviyeler okla gösterilir); sessiz saat, erteleme, alarm
  geçmişi; sıralama, gruplar ve odak modu; satırı sürükleyerek manuel sıralama
  (satır olduğu gibi kalkar, bırakınca yumuşak kayma); **Ctrl+F** ile anında
  sembol/şirket araması. Sağ tıkta taşıma, kopyalama ve Yahoo Finance.
- **Piyasalar:** ABD, BIST ve 7/24 kripto profilleri; BIST tatilleri, ₺ biçimi ve
  çoklu piyasa durumu. PÖ/PS yalnızca ABD borsalarında gösterilir; erken
  kapanış günlerinde seans sınırları 13:00/17:00 ET'ye göre hesaplanır.
- **Görünüm ve tepsi:** Gece / Slate / Grafit / Açık / Kontrast ve cyberpunk
  paletleri (**Neon / Siber / Synth / Blade**), %60–100 opaklık, normal/kompakt,
  kısa geçişler; **Türkçe/English**, tepsi ve otomatik başlatma.
- **Ticker modu (Ctrl+T):** liste yerine tek satır kayan yazı; sembol parçasına
  tıklayınca detay açılır, imleç üzerindeyken kayma durur. Ayarlar → Görünüm
  altında anahtarlanır.
- **Komut paleti (Ctrl+K):** eylemler ve semboller bulanık filtreli listede;
  ok tuşları + Enter.
- **Sembolle karşılaştırma:** detay grafiğinde sağ tık → Karşılaştırma hedefi;
  izleme listesindeki bir sembol ya da endeks üstüne kesikli çizgiyle çizilir
  (1G görünümünde ek API isteği yok).
- **Teknik özet ve konum çubukları:** detay panelinde RSI/MACD/VWAP/ATR özeti,
  gün içi ve 52 hafta konum çubukları; tümü mevcut grafik verisinden yerel
  hesaplanır (ek istek yok).
- **Mini heatmap ve renkler:** kart altında değişim rengine göre tıklanabilir
  sembol karoları; satır sağ tık → **Satır rengi** ile sembol bazlı renk,
  grup etiketleri. Piyasa noktası ipucunda ABD/BIST açılış-kapanış sayaçları.
- **Korelasyon matrisi:** semboller arası gün içi getiri korelasyonu ayrı
  pencerede; detay panelinde en yüksek korelasyonlar bağlantısı. Yerel hesap,
  ek istek yok.
- **Erişilebilirlik ve dock:** büyük metin modu, yüksek kontrast teması;
  sürükleyip bırakınca monitör çalışma alanı kenarına yapışma (görev çubuğu
  hesaba katılır, Ayarlar'dan kapatılabilir).
- **Hacim ve alarmlar:** satır grafiği altında mini hacim barları, hacim
  spike'ında `H` rozeti; alarmlarda hacim katı (HACIM×), RSI üstü/altı ve
  SMA20 kesişimi; isteğe bağlı alarm sesi, tepsi bildirimi.
- **Yenileme profilleri:** Otomatik (sembol sayısına göre ölçeklenir, günde
  ~480 istek bütçesi), Sakin 30 dk, Normal 15 dk, Aktif 5 dk. Ayarlar → Veri
  altında API kullanımı sayacı (günlük istek, kaynak dağılımı, son 429).
- **Listeler ve dağılım:** sağ tık → Listeler ile takip listesi profilleri
  (kaydet/değiştir/sil); Portföy dağılımı penceresi sembol/grup/para birimi
  çubuklarıyla ağırlıkları gösterir; çubuk/pasta grafik seçeneği sunar.
- **Dayanıklılık:** açıkken 15 dk, kapalıyken 60 dk yenileme; başarısız turlarda
  90 s'den başlayıp 15 dk'ya kadar üstel geri çekilme; 429’da `Retry-After`;
  durum satırında son başarılı güncelleme; logda DNS/timeout/HTTP ayrımı;
  Yahoo hatasında Nasdaq yedeği (`NQ` rozeti); sembol haberleri için
  Google News (ABD'de Yahoo Finance yedeği); tek kopya; günde en fazla bir
  güncelleme denetimi.
- **Hız:** değişmeyen satır ve mini grafik yeniden çizilmez; disk grafik önbelleği,
  son fiyat önbelleği ve yeniden kullanılan Yahoo bağlantısı.

Portföy CSV içe aktarma aynı dışa aktarım biçimini kullanır. İlk beş sütun
`Sembol;Adet;Ortalama;Hedef;Not`; fiyat/değer gibi hesaplanan sütunlar ve
`TOPLAM` bölümü yok sayılır. İçe aktarma birleştirme modunda çalışır: dosyada
olmayan mevcut pozisyonlar korunur, aynı semboller kullanıcı onayıyla güncellenir.

## Veri kaynağı

Birincil kaynak `query1.finance.yahoo.com/v8/finance/chart`'tir; Yahoo
başarısız olduğunda (429 hariç) basit ABD sembolleri için Nasdaq'ın gecikmeli
chart endpoint'i denenir. Resmî olmayan endpoint olduğu için istek sayısı
bilinçli olarak düşük tutulur:

- Fiyat + gün istatistikleri + 1G grafiği + temettü/bölünme: **tek istek**
  (`events=div,splits`). Aynı yanıttaki `marketState`, borsa ve saat dilimi
  okunur. ABD, BIST ve kripto profilleri ayrı seans/tatil kuralları kullanır;
  PÖ/PS yalnızca ABD borsalarında gösterilir. BIST dini bayram tablosu
  `market_calendar.py` içinde tutulur ve yıllık güncellenir.
- Seans dışı fiyat (`includePrePost=true`): aynı yanıttaki son 5 dk barından,
  `prev_close`e göre hesaplanır; ayrı istek yok. 1G penceresi `range=1d` yerine
  açık `period1`/`period2` ile istenir — piyasa öncesi saatlerde Yahoo'nun
  önceki seansa düşmesini engeller.
- 1H / 1A / 1Y: sekmeye ilk tıklamada birer istek; sonra önbellekten (1H: 15 dk,
  1A/1Y: 60 dk). Süre dolunca sekme yeniden açıldığında tazelenir.
- Semboller arasında 0,4 s bekleme; varsayılan aralıklarda 5 sembol ≈ günde
  ~300 istek.
- **Yedek:** Yahoo hatasında Nasdaq `info` endpoint'i (`stocks`, gerekirse
  `etf`) fiyat ve işlem zamanı için bir kez, sparkline için `chart` endpoint'i
  (120 günlük seri) bir kez denenir. `/info` yanıtındaki `isRealTime` doğruysa
  altbilgi "Yahoo Finance · Nasdaq", değilse "NQ gecikmeli" gösterir; kartta
  `NQ` rozeti korunur. Yalnız 1–5 harfli sade ABD sembolleri desteklenir;
  429'da yedek denenmez.

**Gecikme:** Yahoo ve Nasdaq verisi gecikmeli olabilir; Nasdaq tarafında
`isRealTime` false ise durum satırı bunu belirtir. Seans dışı fiyatlar düşük
likidite nedeniyle normal seanstan sapabilir. Yatırım kararı için kullanmayın.

## Lisans

MIT — ayrıntılar için [LICENSE](LICENSE). Copyright (c) 2026 Arif Kemal.
