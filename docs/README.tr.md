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

- **Kompakt kart:** Anlık fiyat, günlük değişim, hacim barlı mini grafik, `PÖ`/`PS` seans dışı rozeti, sürükleyerek manuel sıralama ve açılışta önbellekten anında gösterim.
- **Detay paneli:** `1G / 1H / 1A / 1Y` çizgi ve mum grafikleri, sürükleyerek yakınlaştırma, log ölçek, `SMA 20`, gün içi `VWAP` eğrisi, ABD `PÖ`/`PS` seans bantları, isteğe bağlı Wilder `RSI` & `MACD` osilatör alt panelleri, endeks/sembol karşılaştırması, teknik gösterge şeridi, açılış/önceki kapanış/maliyet/hedef tikli konum çubukları, temel veriler ve daraltılabilir haber rayı.
- **Portföy & nakit defteri:** Maliyet, hedef fiyat, not, nakit bakiyeleri, temettü ve realize K/Z defteri, para birimi başına ayrı toplamlar (kur tahmini yapılmaz), CSV içe/dışa aktarma, dağılım grafiği (çubuk/pasta), korelasyon matrisi, tutar gizleme düğmesi ve doğrulanmış tam JSON yedekleme/geri yükleme.
- **Akıllı alarmlar:** Fiyat, günlük değişim, K/Z, hacim katı (`HACIM×`), `RSI` ve `SMA 20` kesişimi alarmları; sessiz saat, erteleme, isteğe bağlı ses ve tepsi bildirimi.
- **Çoklu piyasa:** ABD (erken kapanış ve seans dışı dahil), BIST (tatiller + `₺` biçimi) ve 7/24 kripto profilleri; seansa göre otomatik yenileme hızı.
- **SEC EDGAR 5 Saniyelik Röntgen (ABD hisseleri):** API anahtarsız, isteğe bağlı resmi SEC EDGAR analizi (24 saat önbellekli): nakit/borç, aylık nakit yakımı & runway, 1Y hisse seyreltmesi, 4 çeyrek nakit/hisse trendi, 180 gün `S-3`/`424B*` ve 90 gün kritik `8-K` / `Form 4` / `Rule 144` sinyalleri, tıklanabilir `sec.gov` bağlantıları ve tek tıkla Markdown özet kopyalama.
- **Tema & Düzen Stüdyosu:** Widget üzerinde anlık canlı önizlemeli özel tema editörü (6 ana renkten 20 token otomatik türetimi + açılır 20 token gelişmiş panel, WCAG 2.1 kontrast uyarısı, 20'ye kadar isimli özel tema ve tek tıkla JSON kopyala/yapıştır paylaşımı) ve kart düzeni özelleştirici (`Klasik / Minimal / Trader` şablonları, satır öğesi aç/kapa, `240–380 px` kart genişliği, `0–18 px` köşe yuvarlaklığı, hap/köşeli/sade rozetler, sistem UI ve monospace fiyat fontu seçici).
- **Özelleştirme & hız:** 9 yerleşik tema (4 cyberpunk paleti dahil: **Neon**, **Siber**, **Synth**, **Blade**) + özel temalar, `%60–100` opaklık, normal/kompakt yoğunluk, büyük metin erişilebilirlik modu, kayan ticker modu, mini heatmap, opsiyonel makro şerit, çoklu monitör kenar yapışma, 4x anti-aliased PIL grafikler, sıfır kırpışmalı önbellekli çizim ve SHA-256 doğrulamalı tek tıkla uygulama içi güncelleme.
- **Kibar veri kullanımı:** Döngüde sembol başına tek Yahoo Finance isteği, hata durumunda anahtarsız Nasdaq yedeği (`NQ` rozeti), üstel geri çekilme ve `429 Retry-After` uyumu (5 sembol ≈ günde ~300 istek).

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
</table>

---

## Klavye Kısayolları

| Kısayol | İşlem |
|---|---|
| `Ctrl+Alt+S` | Widget'ı her yerden göster / gizle |
| `Ctrl+K` | Komut paleti (bulanık eylem ve sembol araması) |
| `Ctrl+T` | Tek satır kayan ticker modu |
| `Ctrl+F` | Anında sembol / şirket filtresi |
| `Esc` | Detay panelini / etkin pencereyi kapat |

Sembol, portföy, alarm, grafik katmanı, sıralama ve tüm ayarlar için kartta, satırda veya grafikte sağ tıklaman yeterli.

---

<details>
<summary><strong>Veri kaynağı, istek bütçesi ve CSV biçimi</strong></summary>

### Veri Kaynağı
- **Birincil:** `query1.finance.yahoo.com/v8/finance/chart` — fiyat, gün istatistikleri, 1G grafiği ve temettü/bölünme işaretleri (`events=div,splits`) sembol başına **tek istekte** gelir.
- **Seans dışı:** `includePrePost=true` ve açık `period1`/`period2` penceresiyle ek istek olmadan hesaplanır.
- **1H / 1A / 1Y, temel veriler & haberler:** Yalnızca açıldığında istenir ve önbelleklenir (`1H`: 15 dk, `1A/1Y`: 60 dk, temel veriler: 6 sa, haberler: 30 dk).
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

StockWidget telemetri, analitik, çökme raporu veya kişisel veri **toplamaz** ve kullanıcı verilerini hiçbir harici sunucuya **göndermez**. Tüm izleme listeleri, portföy pozisyonları, alarmlar, notlar ve tercihler yalnızca yerel `%APPDATA%\StockWidget\` klasöründe saklanır. Ağ istekleri yalnızca halka açık piyasa fiyatları, grafikler, haberler ve temel veriler (Yahoo Finance / Nasdaq) ile yeni GitHub sürümlerini denetlemek (`api.github.com`) için yapılır.

## Kod İmzalama

Sürüm çıktıları [GitHub Actions](../.github/workflows/release.yml) üzerinde tekrarlanabilir şekilde, SLSA yapı kanıtı ve CycloneDX SBOM ile üretilir. Ücretsiz açık kaynak Windows kod imzalama için [SignPath Foundation](https://signpath.org/) başvurusu yapılmıştır; onay sonrasında resmi `v*` sürümleri SignPath Foundation sertifikasıyla imzalanacaktır (ayrıntılar: [docs/imzalama.md](imzalama.md)).

---

## Lisans

MIT — ayrıntılar için [LICENSE](../LICENSE). Copyright (c) 2026 Arif Kemal.
