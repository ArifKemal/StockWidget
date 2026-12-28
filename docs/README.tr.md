<div align="center">

# StockWidget

**Windows masaüstünde her zaman üstte kalan hafif hisse & portföy takip widget'ı.**  
API anahtarı, hesap veya abonelik gerekmez. Türkçe & English arayüz.

[![CI](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml/badge.svg)](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ArifKemal/StockWidget)](https://github.com/ArifKemal/StockWidget/releases/latest)
[![Lisans: MIT](https://img.shields.io/github/license/ArifKemal/StockWidget)](../LICENSE)
![Windows 10/11 64-bit](https://img.shields.io/badge/platform-Windows%2010%2F11%2064--bit-0078D6)

[Son Sürümü İndir (`.exe`)](https://github.com/ArifKemal/StockWidget/releases/latest) · [Scoop ile Kur](#indir--kur) · [🇬🇧 English README](../README.md)

<img src="demo.gif" width="880" alt="StockWidget demo: komut paleti, detay paneli, VWAP & mum crosshair, portföy grafiği, dağılım donut, SEC X-Ray, ayarlar ve 9 tema">

</div>

---

## İndir / Kur

### Doğrudan İndirme (Önerilen)
[Releases](https://github.com/ArifKemal/StockWidget/releases/latest) sayfasından **`StockWidget-<sürüm>.exe`** dosyasını indirip çift tıkla — kurulum gerekmez (Windows 10/11 64-bit).

| Dosya | Ne zaman |
|---|---|
| **`StockWidget-<sürüm>.exe`** | **Önerilen.** Tek dosya, kurulumsuz, hemen çalışır. |
| `StockWidget-<sürüm>-setup.exe` | Başlat kısayolu, otomatik başlatma ve kaldırma kaydı istersen. |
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

- **SmartScreen:** Dosyalar kod imzalı değil. *"Windows korumalı bilgisayarınızı korudu"* uyarısında **Ek bilgi → Yine de çalıştır** deyin (kendiniz derlerseniz uyarı çıkmaz; ayrıntı: [imzalama.md](imzalama.md)).
- **Ayar konumu:** Varsayılan olarak `%APPDATA%\StockWidget` altında tutulur. Exe'nin yanında saklamak için:
  ```powershell
  $env:SW_DATA_DIR = "$PWD\veri"
  .\StockWidget-<sürüm>.exe
  ```

</details>

---

## Öne Çıkan Özellikler

- **Kompakt kart:** Canlı fiyat değişiminde yumuşak yeşil/kırmızı tick parlaması, hacim barlı mini grafikler, `PÖ`/`PS` rozetleri, otomatik gizlenen üst **İzleme Listesi & Grup hızlı sekme şeridi** (`Ctrl+1..9` & `Ctrl+K`), sürükle-bırak sıralama, silmede hover'da duraklayan 5 sn **Geri Al** şeridi ve önbellekten anında açılış.
- **Zengin detay paneli:** `1G / 1H / 1A / 1Y` 4x anti-aliased çizgi ve mum grafikleri, sürükleyerek yakınlaştırma, **`Shift+Sürükle` aralık ölçümü** (`+$ / % / süre`), **sürüklenebilir grafik alarm çizgileri & kalıcı yatay fiyat seviyeleri/notları** (`Destek / Direnç / Giriş`), log ölçek, `SMA 20`, gün içi `VWAP`, ABD `PÖ`/`PS` bantları, opsiyonel `RSI` & `MACD` panelleri, endeks karşılaştırması, temel veriler ve daraltılabilir haber rayı.
- **Portföy & dağılım:** Maliyet, hedef fiyat, not, nakit ve temettü/realize K/Z defteri, **birleşik çoklu döviz FX portföy toplamları** (`Ayrı / USD / TRY / EUR`), CSV içe/dışa aktarma, **Çubuk / Pasta / tıklanabilir Finviz tarzı Treemap** (`Günlük % / K/Z %` geçişli) dağılım görünümleri, korelasyon matrisi, tutar gizleme ve doğrulanmış JSON yedekleme/geri yükleme.
- **Akıllı alarmlar & yaklaşan olaylar:** Fiyat (grafikte canlı sürükleme dahil), günlük değişim, K/Z, `HACIM×`, `RSI` ve `SMA 20` kesişimi alarmları; **geçmiş tetikleme sayısı önizlemesi**, sessiz saat, erteleme, opsiyonel ses ve tepsi bildirimi — ayrıca isteğe bağlı **Yaklaşan Olaylar** takvimi (`Bilanço` & `Temettü / Ex-Div`, 12 sa önbellekli).
- **SEC EDGAR 5 Saniyelik Röntgen (ABD hisseleri):** API anahtarsız, isteğe bağlı resmi SEC EDGAR analizi (24 sa önbellekli) — nakit/borç, aylık yakım & runway, 1Y seyreltme, 4 çeyrek trendi, 180g `S-3`/`424B*` & 90g `8-K`/`Form 4` sinyalleri, tıklanabilir `sec.gov` linkleri ve Markdown özet kopyalama.
- **Tema & Düzen Stüdyosu:** Canlı önizlemeli özel tema editörü: **duvar kağıdından / görselden palet çıkarma**, 6 ana renkten 20 token otomatik türetimi (+ 20 token gelişmiş panel), WCAG 2.1 kontrast rozeti, 20'ye kadar kayıtlı özel tema ve JSON kopyala/yapıştır paylaşımı; tam kart düzeni (`Klasik / Minimal / Trader`, satır öğeleri, `240–380 px` genişlik, köşe yuvarlaklığı, rozetler, sistem fontları).
- **Hızlı & klavye odaklı:** 9 yerleşik tema (**Gece**, **Slate**, **Grafit**, **Açık**, **Kontrast**, **Neon**, **Siber**, **Synth**, **Blade**) + 20'ye kadar özel tema, `Ctrl+K` komut paleti, aranabilir `? / F1` kısayol rehberi, kayan ticker, mini heatmap, makro şerit, çoklu monitör kenar yapışma, tek seferlik *Neler yeni?* kartı ve SHA-256 doğrulamalı tek tıkla güncelleme.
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
| `Ctrl+K` | Komut paleti (bulanık eylem, liste/grup, yaklaşan olaylar, tema ve sembol araması) |
| `Ctrl+1..9` | Hızlı sekme şeridinde izleme listesi / grup değiştir |
| `?` / `F1` | Gruplanmış ve aranabilir klavye kısayolları rehberi |
| `Shift+Sürükle` | Detay grafiğinde iki nokta arası fiyat, `%` ve süre ölçümü |
| `Ctrl+F` | Anında sembol / şirket filtresi |
| `Ctrl+H` / `Ctrl+T` | Mini heatmap şeridi / kayan ticker modu |
| `F5` | Fiyatları hemen yenile |
| `Esc` | Aramayı, detay panelini veya etkin pencereyi kapat |

Sembol, portföy, alarm, grafik katmanı, sıralama ve tüm ayarlar için kartta, satırda veya grafikte sağ tıklaman yeterli.

---

<details>
<summary><strong>Veri kaynağı, istek bütçesi ve CSV biçimi</strong></summary>

### Veri Kaynağı
- **Birincil:** `query1.finance.yahoo.com/v8/finance/chart` — fiyat, gün istatistikleri, 1G grafiği ve temettü/bölünme işaretleri (`events=div,splits`) sembol başına **tek istekte** gelir.
- **Seans dışı:** `includePrePost=true` ve açık `period1`/`period2` penceresiyle ek istek olmadan hesaplanır.
- **1H / 1A / 1Y, temel veriler & SEC Röntgen:** Yalnızca açıldığında istenir ve önbelleklenir (`1H`: 15 dk, `1A/1Y`: 60 dk, temel veriler: 6 sa, haberler: 30 dk, SEC EDGAR `data.sec.gov` / `www.sec.gov`: 24 sa).
- **Otomatik yedek:** Yahoo hatasında (`429` hariç) 1–5 harfli ABD sembollerinde Nasdaq'ın anahtarsız `/info` + `/chart` uçları denenir (`NQ` rozeti; altbilgi gerçek zamanlı/gecikmeli durumunu gösterir).
- **Yenileme profilleri:** Otomatik (günde ~480 istek bütçesi), Sakin (30 dk), Normal (15 dk), Aktif (5 dk); günlük kullanım sayaçları **Ayarlar → Veri** altında görünür.

### Portföy CSV Biçimi
- İlk beş sütun: `Sembol;Adet;Ortalama;Hedef;Not` (dışa aktarımla aynı).
- Hesaplanan sütunlar ve `TOPLAM` bölümü yok sayılır; içe aktarma birleştirme modunda çalışır ve mevcut pozisyon güncellemelerinde onay ister.

> **Uyarı:** Yahoo ve Nasdaq verisi gecikmeli olabilir; seans dışı fiyatlar düşük likidite nedeniyle normal seanstan sapabilir. Yatırım tavsiyesi değildir.

</details>

<details>
<summary><strong>Kaynaktan çalıştırma ve geliştirme</strong></summary>

```powershell
python -m pip install -r requirements-dev.txt
python src/stock_widget.py
```

Kök dizinden doğrulama komutları:
```powershell
python -m ruff check .
python -m mypy
python -m unittest discover -s tests -t .
python tools/ui_matrix.py
```

</details>

---

## Gizlilik

StockWidget telemetri, analitik, çökme raporu veya kişisel veri **toplamaz** ve kullanıcı verilerini hiçbir harici sunucuya **göndermez**. Tüm izleme listeleri, portföy pozisyonları, alarmlar, notlar ve tercihler yalnızca yerel `%APPDATA%\StockWidget\` klasöründe saklanır. Ağ istekleri yalnızca halka açık piyasa fiyatları, grafikler, haberler ve temel veriler (Yahoo Finance / Nasdaq), isteğe bağlı SEC Röntgen açıldığında resmi SEC bildirimleri (`data.sec.gov` / `www.sec.gov`) ile yeni GitHub sürümlerini denetlemek (`api.github.com`) için yapılır.

## Kod İmzalama

Sürüm çıktıları [GitHub Actions](../.github/workflows/release.yml) üzerinde tekrarlanabilir şekilde, SLSA yapı kanıtı ve CycloneDX SBOM ile üretilir. Ücretsiz açık kaynak Windows kod imzalama için [SignPath Foundation](https://signpath.org/) başvurusu yapılmıştır; onay sonrasında resmi `v*` sürümleri SignPath Foundation sertifikasıyla imzalanacaktır (ayrıntılar: [docs/imzalama.md](imzalama.md)).

---

## Lisans

MIT — ayrıntılar için [LICENSE](../LICENSE). Copyright (c) 2026 Arif Kemal.
