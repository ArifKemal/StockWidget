<div align="center">

# StockWidget

**Native Rust ve GPU hızlandırmalı, Windows masaüstünde her zaman üstte kalan hisse & portföy takip widget'ı.**  
API anahtarı, hesap, abonelik veya WebView/Electron gerekmez. Türkçe & English arayüz.

[![CI](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml/badge.svg)](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ArifKemal/StockWidget)](https://github.com/ArifKemal/StockWidget/releases/latest)
[![Lisans: MIT](https://img.shields.io/github/license/ArifKemal/StockWidget)](../LICENSE)
![Rust](https://img.shields.io/badge/built%20with-Rust%20%2B%20Direct3D%2011-DE3F24)
![Windows 10/11 64-bit](https://img.shields.io/badge/platform-Windows%2010%2F11%2064--bit-0078D6)

[Son Sürümü İndir (`.exe`)](https://github.com/ArifKemal/StockWidget/releases/latest) · [Scoop ile Kur](#indir--kur) · [🇬🇧 English README](../README.md)

<img src="demo.gif" width="520" alt="StockWidget demo: farklı grafikler, sağ tık menüsü, VWAP ve Shift+Sürükle ölçüm, mum grafiği, temel veriler, SEC Röntgen, portföy treemap, ayarlar ve 9 tema">

</div>

---

<a id="indir--kur"></a>
## İndir / Kur

### Doğrudan İndirme (Önerilen)
[Releases](https://github.com/ArifKemal/StockWidget/releases/latest) sayfasından **`StockWidget-<sürüm>.exe`** dosyasını indirip çift tıkla — kurulum gerekmez (Windows 10/11 64-bit).

| Dosya | Ne zaman |
|---|---|
| **`StockWidget-<sürüm>.exe`** | **Önerilen.** Tek native dosya, kurulumsuz, hemen çalışır. |
| `StockWidget-<sürüm>-setup.exe` | Başlat kısayolu, otomatik başlatma ve Windows kaldırma kaydı istersen. |
| `StockWidget-<sürüm>-portable.zip` | Tek dosya antivirüs tarafından engellenirse (klasörlü yedek). |

### Paket Yöneticileri
```powershell
# Scoop (bugün çalışıyor)
scoop bucket add stockwidget https://github.com/ArifKemal/StockWidget
scoop install stockwidget
```

> **Winget:** `winget-pkgs` incelemesinde — kabul edilince: `winget install ArifKemal.StockWidget`.

<details>
<summary>SmartScreen uyarısı ve taşınabilir veri klasörü (<code>SW_DATA_DIR</code>)</summary>

- **SmartScreen:** Dosyalar şu an kod imzalı değil. *"Windows korumalı bilgisayarınızı korudu"* uyarısında **Ek bilgi → Yine de çalıştır** deyin (kendiniz derlerseniz uyarı çıkmaz; ayrıntı: [imzalama.md](imzalama.md)).
- **Ayar konumu:** Varsayılan olarak `%APPDATA%\StockWidget` altında tutulur (mevcut `v1.x` `config.json` dosyalarıyla %100 uyumlu). Exe'nin yanında saklamak için:
  ```powershell
  $env:SW_DATA_DIR = "$PWD\veri"
  .\StockWidget-<sürüm>.exe
  ```

</details>

---

## Öne Çıkan Özellikler

- **Native Rust & Direct3D 11 (`v2.0.0`):** DWM/DirectComposition saydamlığı, sıfır WebView/Electron yükü, tek örnek (single-instance) kilidi, yerleşik Win32 sistem tepsisi, genel göster/gizle kısayolu (`Ctrl+Alt+S`) ve önbellekten anında açılış.
- **Kompakt kart:** Canlı fiyatlar, GPU çizimli hacim barlı mini grafikler, `PÖ`/`PS` rozetleri, izleme listesi ve grup filtreleme, makro şerit, satır sıralama, silmede 5 sn **Geri Al** şeridi ve sağ tık menüleri.
- **Zengin detay paneli:** `1G / 1H / 1A / 1Y` GPU çizimli çizgi ve mum grafikleri, **`Shift+Sürükle` aralık ölçümü** (`+$ / % / süre`), gün içi `VWAP`, opsiyonel `RSI` & `MACD` alt panelleri, temel veriler ve yan yana RSS haber rayı (Google News + Yahoo Finance).
- **Portföy & dağılım:** Maliyet, hedef fiyat, not, **birleşik çoklu döviz FX portföy toplamları** (`Ayrı / USD / TRY / EUR`), CSV dışa aktarma, **Çubuk / Pasta / Finviz tarzı Treemap** dağılım görünümleri, 30 günlük korelasyon matrisi, gizlilik maskesi (`Ctrl+H`) ve JSON yedek dışa aktarma.
- **Akıllı alarmlar & yaklaşan olaylar:** Fiyat, günlük değişim, K/Z, `HACIM×`, `RSI` ve `SMA 20` kesişimi alarmları ve alarm geçmişi — ayrıca isteğe bağlı **Yaklaşan Olaylar** takvimi (`Bilanço` & `Temettü / Ex-Div`, 12 sa önbellekli).
- **SEC EDGAR 5 Saniyelik Röntgen (ABD hisseleri):** API anahtarsız, isteğe bağlı resmi SEC EDGAR analizi (24 sa önbellekli) — nakit/borç, aylık yakım & runway, 1Y seyreltme, 4 çeyrek trendi, 180g `S-3`/`424B*` & 90g `8-K`/`Form 4` insider sinyalleri ve tıklanabilir `sec.gov` linkleri.
- **Tema & Düzen Stüdyosu:** 9 yerleşik tema (**Gece**, **Slate**, **Grafit**, **Açık**, **Kontrast**, **Neon**, **Siber**, **Synth**, **Blade**) + özel **Windows duvar kağıdından palet çıkarma** (6 ana renkten 20 token otomatik türetimi, WCAG 2.1 kontrast rozeti) ve kart düzeni ayarları (`240–380 px` genişlik, yoğunluk, opaklık, rozet stili, satır öğeleri).
- **Çoklu piyasa & kibar veri kullanımı:** ABD (erken kapanış + seans dışı), BIST (tatiller + `₺`) ve 7/24 kripto profilleri — döngüde sembol başına tek Yahoo isteği, anahtarsız Nasdaq yedeği (`NQ` rozeti), üstel geri çekilme ve `429 Retry-After` uyumu (5 sembol ≈ günde ~300 istek).

---

## Ekran Görüntüleri

<table>
  <tr>
    <td align="center" width="38%">
      <img src="ekran-ana.png" alt="Ana kompakt hisse kartı"><br>
      <sub>Ana kart, mini grafikler ve portföy özeti</sub>
    </td>
    <td align="center" width="62%">
      <img src="ekran-detay.png" alt="Detay grafik paneli ve haber rayı"><br>
      <sub>Detay paneli: grafik, pozisyon göstergeleri, konum tikleri, teknik şerit ve haberler</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="44%">
      <img src="ekran-studio.png" alt="Tema ve Düzen Stüdyosu ve duvar kağıdından palet çıkarma"><br>
      <sub>Tema &amp; Düzen Stüdyosu: canlı önizleme, WCAG rozeti ve duvar kağıdından palet</sub>
    </td>
    <td align="center" width="56%">
      <img src="ekran-treemap.png" alt="Portföy dağılımı Finviz tarzı Treemap"><br>
      <sub>Portföy dağılımı: Çubuk, Pasta ve Finviz tarzı Treemap</sub>
    </td>
  </tr>
</table>

---

## Klavye Kısayolları

| Kısayol | İşlem |
|---|---|
| `Ctrl+Alt+S` | Widget'ı her yerden göster / gizle |
| `Ctrl+K` | Komut paletini aç / kapat (bulanık eylem, modal, tema ve sembol araması) |
| `Ctrl+F` | Anında sembol / şirket filtresini aç / kapat |
| `F5` / `Ctrl+R` | Fiyatları hemen yenile |
| `Ctrl+H` | Gizlilik modunu aç / kapat (portföy tutarlarını maskele) |
| `F1` | Klavye kısayolları rehberini aç |
| `↑` / `↓` & `Enter` | Takip listesi satırlarında gezin ve detay panelini aç |
| `Shift+Sürükle` | Detay grafiğinde iki nokta arası fiyat, `%` ve süre ölçümü |
| `Esc` | Kademeli kapat (menü → modal → arama → detay → seçim) |

Sembol, portföy, alarm, tema ve tüm ayarlar için kartta, satırda veya detay panelinde sağ tıklaman yeterli.

---

<details>
<summary><strong>Veri kaynağı, istek bütçesi ve CSV biçimi</strong></summary>

### Veri Kaynağı
- **Birincil:** `query1.finance.yahoo.com/v8/finance/chart` — fiyat, gün istatistikleri, 1G grafiği ve temettü/bölünme işaretleri (`events=div,splits`) sembol başına **tek istekte** gelir.
- **Seans dışı:** `includePrePost=true` ve açık `period1`/`period2` penceresiyle ek istek olmadan hesaplanır.
- **1H / 1A / 1Y, temel veriler, haberler & SEC Röntgen:** Yalnızca açıldığında istenir ve önbelleklenir (`1H`: 15 dk, `1A/1Y`: 60 dk, temel veriler: 6 sa, Google News & Yahoo Finance RSS haberleri: 30 dk, yaklaşan olaylar: 12 sa, SEC EDGAR `data.sec.gov` / `www.sec.gov`: 24 sa).
- **Otomatik yedek:** Yahoo hatasında (`429` hariç) 1–5 harfli ABD sembollerinde Nasdaq'ın anahtarsız `/info` + `/chart` uçları denenir (`NQ` rozeti; altbilgi gerçek zamanlı/gecikmeli durumunu gösterir).
- **Yenileme profilleri:** Otomatik (günde ~480 istek bütçesi), Sakin (30 dk), Normal (15 dk), Aktif (5 dk).

### Portföy CSV Biçimi
- İlk beş sütun: `Sembol;Adet;Ortalama;Hedef;Not` (dışa aktarımla aynı).
- Hesaplanan sütunlar ve `TOPLAM` bölümü yok sayılır; içe aktarma mevcut pozisyonlarla güvenli biçimde birleşir.

> **Uyarı:** Yahoo ve Nasdaq verisi gecikmeli olabilir; seans dışı fiyatlar düşük likidite nedeniyle normal seanstan sapabilir. Yatırım tavsiyesi değildir.

</details>

<details>
<summary><strong>Kaynaktan derleme ve mimari (Rust)</strong></summary>

Windows 10/11 (64-bit) ve Rust MSVC araç zinciri gerekir.

```powershell
# Release modunda çalıştır
cargo run --release -p stock-widget

# Tüm workspace testleri ve Clippy denetimleri
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings

# Windows kurulum paketini derle (Inno Setup 6)
cargo build --release -p stock-widget
ISCC.exe packaging\installer.iss
```

Workspace mimarisi:
- `crates/core` — Piyasa verileri (Yahoo Finance / Nasdaq / FX / RSS), SEC EDGAR Röntgen, yaklaşan olaylar, portföy & alarm motoru, grafik matematiği, tema türetimi & duvar kağıdından palet çıkarma, TR/EN yerelleştirme
- `crates/win32` — [`microsoft/windows-rs`](https://github.com/microsoft/windows-rs) ile native Windows entegrasyonu (DirectComposition/DWM saydamlığı, her zaman üstte, çoklu monitör çalışma alanı, `Shell_NotifyIconW` sistem tepsisi, `RegisterHotKey`, otomatik başlatma, tek örnek kilidi)
- `crates/app` — [`zed-industries/gpui`](https://github.com/zed-industries/gpui) ve [`longbridge/gpui-kit`](https://github.com/longbridge/gpui-kit) ile GPU hızlandırmalı Direct3D 11 arayüz ve etkileşimli canvas grafikleri

> Eski Python v1.x kaynak kodu [`archive/python-v1`](https://github.com/ArifKemal/StockWidget/tree/archive/python-v1) dalında arşivlenmiştir.

</details>

---

## Gizlilik

StockWidget telemetri, analitik, çökme raporu veya kişisel veri **toplamaz** ve kullanıcı verilerini hiçbir harici sunucuya **göndermez**. Tüm izleme listeleri, portföy pozisyonları, alarmlar, notlar ve tercihler yalnızca yerel `%APPDATA%\StockWidget\` klasöründe saklanır. Ağ istekleri yalnızca halka açık piyasa fiyatları, grafikler, temel veriler ve RSS haberleri (Yahoo Finance, Nasdaq, Google News) ile isteğe bağlı SEC Röntgen açıldığında resmi SEC bildirimleri (`data.sec.gov` / `www.sec.gov`) için yapılır.

## Kod İmzalama

Sürüm çıktıları [GitHub Actions](../.github/workflows/release.yml) üzerinde tekrarlanabilir şekilde, `SHA256SUMS.txt` doğrulama özetleri ve [SLSA yapı kanıtı](https://github.com/ArifKemal/StockWidget/attestations) ile üretilir. Ücretsiz açık kaynak Windows kod imzalama için [SignPath Foundation](https://signpath.org/) başvurusu yapılmıştır; onay sonrasında resmi `v*` sürümleri SignPath Foundation sertifikasıyla imzalanacaktır (ayrıntılar: [imzalama.md](imzalama.md)).

---

## Lisans

MIT — ayrıntılar için [LICENSE](../LICENSE). Copyright (c) 2026 Arif Kemal.
