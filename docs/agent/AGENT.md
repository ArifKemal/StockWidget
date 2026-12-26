# AGENTS.md — Borsa Widget (StockWidget)

Windows masaüstü hisse widget'ı. Python/Tkinter uygulaması; UI `stock_widget.py`,
saf veri/config/ağ mantığı ayrı modüllerde. Sembol listesi
`config.json`'dan gelir (varsayılan AAPL, MSFT, NVDA, GOOGL, AMZN), Yahoo Finance'in
ücretsiz chart endpoint'ini kullanır. UI metinleri Türkçe, UTF-8.

## Dosyalar
- `stock_widget.py` — Tkinter UI, ana kart çizimi, ayarlar, güncelleme denetimi; eski genel API için uyumluluk cephesi
- `ticker_ui.py` — makro özet şeridi, ısı haritası şeridi ve kayan yazı (ticker) görünümü (`sw.THEME` tipli)
- `fetch_engine.py` — veri çekme döngüsü, kuyruk tüketimi, piyasa faz özeti ve alarm değerlendirme/bildirim motoru
- `tray_ui.py` — sistem tepsisi (`pystray`) simgesi ve pencere göster/gizle solma yaşam döngüsü
- `win32_ipc.py` — Win32 tek örnek, sinyal/IPC, global kısayol, otomatik başlatma, Nuitka `--onefile` gerçek `.exe` yolu (`is_frozen`/`real_executable_path`) ve `_MEI` temizliği
- `market_data.py` — grafik serisi bellek/disk önbelleği, Yahoo crumb, temel veriler ve sembol çözümleme
- `updater.py` / `updater_ui.py` — uygulama içi SHA-256 doğrulamalı tek tıkla güncelleme motoru (`setup.exe /SILENT` veya Nuitka/PyInstaller `onefile` güvenli değiştirme) ve modern penceresi
- `ui_kit.py` — paylaşılan modern Tkinter bileşenleri (`dark_title_bar`, `modern_button`, `modern_entry`, `modern_checkbutton`, `modern_scrollbar`, `modern_card`, `dialog_header`, `round_rect`), renk/animasyon ve Tk yaşam döngüsü yardımcıları; `apply_palette` içinde `sync_theme(theme)` ile senkronlanır
- `detail_panel.py` / `detail_overlays.py` / `detail_alarm_ui.py` — DetailPanel (grafik/haber/karşılaştırma UI'ı), grafik katman çizimleri (osilatörler, VWAP, SMA, seans bantları, olay işaretleri, alarm/pozisyon çizgileri) ve grafik sağ-tık alarm diyaloğu; renk ve
  paylaşılan yardımcılara `_swm()` ile çağrı anında ana modülden erişir
  (tema değişimi için zorunlu). Ana modül `sys.modules["stock_widget"]`'a
  kendini bağlar — script/frozen modda aynı nesne
- `dialogs.py` — sağ tık diyalogları (ayarlar/sembol/grup/alarm/portföy/
  dağılım/korelasyon/liste kaydet); modül seviyesi fonksiyonlar ilk parametresi
  `self` olacak şekilde yazılır ve StockWidget gövdesinde metot olarak bağlanır.
  Renk/yardımcı erişimi yine `_swm()` ile
- `dialogs_cashflow.py` — nakit bakiyesi + temettü/realize k-z editorü;
  `dialogs.py`'den ayrılan bağımsız diyalog modülü
- `dialogs_allocation.py` / `dialogs_correlation.py` / `dialogs_palette.py` / `dialogs_studio.py` —
  portföy dağılım grafiği, korelasyon matrisi, Ctrl+K komut paleti ve 2 sekmeli canlı Tema & Düzen Stüdyosu
- `theme_engine.py` — saf renk matematiği (6 tohum → 20 token türetimi, WCAG 2.1 kontrast, özel tema şeması, JSON paylaşım, `classic`/`minimal`/`trader` kart düzen şablonları; Tk yok)
- `portfolio_chart.py` — `dialogs_portfolio.py`'den ayrılan ayarlanabilir portföy takip grafiği (7G/30G/90G/TÜMÜ, Değer/Getiri %, PIL gradient, maliyet çizgisi, crosshair ve 1-gün boş durum kartı)
- `detail_news_ui.py` — detay paneli haber rayının canvas çizimi ve hover/tıklama etiketleri
- `data_transfer_ui.py` — portföy CSV içe/dışa aktarma ve tam yedekleme/geri
  yükleme UI akışları; path/sürüm/test patch noktalarını `_swm()` ile ana modülden okur
- `fundamentals.py` — Yahoo temel veri yanıtlarının saf parserı ve compact sayı biçimi
- `fundamentals_ui.py` — detay panelinin kullanıcı tetiklemeli temel veri penceresi
- `sec_xray.py` / `sec_xray_ui.py` — SEC EDGAR tabanlı ABD hissesi '5 Saniyelik Röntgen' motoru ve modern UI penceresi (nakit/borç, runway, 1Y seyreltme, son 180g S-3/424B, 90g Form 4/Rule 144, tıklanabilir SEC bildirimleri; 24 saat önbellekli)
- `rendering.py` — PIL sparkline/mum grafiği üretimi; Tk'den bağımsız Image döndürür
- `menus.py` — sağ tık menü kurulumu (ana menü, grup/liste/sıralama cascadeleri,
  satır menüsü); aynı `self`-parametreli bağlama deseni
- `config_store.py` — config şeması/doğrulama, atomik JSON yazma, snapshot ve portföy/alarm geçmişi
- `quotes.py` — Yahoo quote ayrıştırma ve Nasdaq yedeği orkestrasyonu
- `net.py` — ortak HTTP session, hata sınıflandırma, 429/Retry-After yardımcıları
- `market_time.py` — NYSE takvimi, seans, veri yaşı/tazelik ve gece penceresi
- `portfolio_logic.py` — portföy/alarm hesapları, CSV dışa/içe aktarma doğrulaması
- `formatting.py` — para/hacim biçimlendirme
- `win32_screen.py` — sanal masaüstü ve çoklu monitör pencere kırpma yardımcıları
- `sw_types.py` — paylaşılan TypedDict şekilleri (QuoteDict/PositionDict/AlarmDict)
- `README.md` — kullanıcı dokümanı (indirme, hızlı başlangıç, özellikler, veri kaynağı, ayarlar)
- `AGENT.md` — bu dosya: mimari kurallar + değişiklik günlüğü
- `docs/agent/AGENT-FEATURES.md` — ücretsiz paket turunun ajan analiz haritası (config
  şeması, fonksiyon sözleşmeleri, veri akışı, test kancaları, geri alma)
- `AGENT-MEMORY.md` — yalnızca yerel ajan hafızası; `.gitignore`'da, repoya
  girmez (kullanıcı tercihleri, kurulum durumu, regresyon tuzakları)
- `tests/test_stock_widget.py` — stdlib `unittest` birim testleri (ağa çıkmaz)
- `market_calendar.py` — ABD/BIST/kripto profilleri, TR tatilleri (tipli modül)
- `i18n.py` — TR/EN arayüz çevirisi; Tk metinlerini tek noktadan çevirir
- `mypy.ini` — kademeli tip kontrolü; UI + 14 yardımcı modül
- `LICENSE` — MIT (2026 Arif Kemal)
- `packaging/StockWidget-onefile.spec` — PyInstaller **onefile** derleme tanımı (ana indirme)
- `packaging/StockWidget.spec` — PyInstaller onedir derleme tanımı (ZIP yedeği)
- `packaging/installer.iss` — Inno Setup 6 kullanıcı bazlı kurulum betiği (isteğe bağlı)
- `packaging/version_info.txt` — exe sürüm bilgisi (PyInstaller)
- `tools/bump_version.py` — sürümü kaynak + `packaging/version_info.txt` + `packaging/installer.iss`'e yazar
- `tools/screenshot.py` — README görsellerini gerçek uygulamadan üretir
  (sabit sahte veri, ağsız, 2x; widget topmost, backdrop onun altında;
  kısayol thread'i "registered" ile değiştirilir; boş yakalarsa mevcut
  dosyayı silmez, sıfırdan farklı çıkış kodu verir)
- `tools/ui_matrix.py` — tema × yoğunluk × `SW_SCALE` GUI matrisi (ağsız, traysiz)
- `tools/record_demo.py` — README demo GIF'ini gerçek uygulamadan kaydeder
  (screenshot.py ile aynı sahte veri düzeneği; `DATA_DIR` onun diziniyle
  aynı olmalı yoksa varsayılan 5 sembol yüklenir; senaryo adımları ms bazlı,
  kare süresi gerçek geçen süreden hesaplanır)
- `tools/social_preview.py` — GitHub sosyal önizleme görselini (1280x640)
  mevcut ekran görüntülerinden üretir; repo Settings'e elle yüklenir
- `tools/render_manifests.py` — Winget/Scoop şablonlarını sürüm+hash ile doldurur
- `packaging/winget`, `packaging/scoop` — ücretsiz dağıtım manifest şablonları
- `.github/dependabot.yml` — pip ve GitHub Actions güncellemesi; şu an
  `open-pull-requests-limit: 0` ile kapalı (depo tek dallı kalsın diye)
- `.github/workflows/ci.yml` / `release.yml` — test+derleme / etiketli sürüm
- `tools/legacy/toggle.vbs` — kaynak modunda masaüstü kısayolu (kurulu sürümde `StockWidget.exe --toggle`)
- `tools/legacy/install_startup.ps1` / `tools/legacy/uninstall_startup.ps1` — eski kaynak modu otostart betikleri
- `requirements.txt` — requests, pystray, pillow (pystray/pillow opsiyonel)
- `docs/ekran-ana.png`, `docs/ekran-detay.png`, `docs/ekran-ayarlar.png` —
  README ekran görüntüleri (`tools/screenshot.py` üretir; veri sahte, ağ yok)
- `docs/imzalama.md` — kod imzalama (SmartScreen / SignPath) durumu ve adımları
- `config.json` / `sw.log` / `snapshot.json` / `update.json` — kaynak modunda çalışma zamanı dosyaları, `.gitignore`'da
- `%APPDATA%\StockWidget\` — kurulu/portatif sürümde ayar + log + son fiyatlar (SW_DATA_DIR ile değiştirilebilir)
- `build/`, `dist/`, `dist-onefile/`, `Output/` — derleme çıktıları, `.gitignore`'da

## Repo düzeni ve geri dönüş (2026-11-22)

Tek dal: **main**. Klasör düzeni:

- Kök: `stock_widget.py`, saf yardımcı modüller (`config_store.py`, `quotes.py`,
  `net.py`, `market_time.py`, `portfolio_logic.py`, `formatting.py`,
  `win32_screen.py`), `market_calendar.py`, `i18n.py`, `README.md`,
  `LICENSE`, `AGENT.md`, `mypy.ini`, `requirements*.txt`
- `tests/test_stock_widget.py` — unittest
- `assets/stock.ico` — kaynak + PyInstaller ikonu
- `packaging/` — `.spec`, `installer.iss`, `version_info.txt`, Winget/Scoop
- `docs/agent/AGENT-FEATURES.md`; `AGENT-MEMORY.md` (yerel, `.gitignore`'da)
- `tools/` ve `tools/legacy/` (eski kaynak-modu scriptleri)

Komutlar **kök dizinden** çalışır:
```powershell
python -m unittest discover -s tests -t .
python -m PyInstaller --noconfirm --clean packaging/StockWidget.spec
python -m PyInstaller --noconfirm --clean --distpath dist-onefile packaging/StockWidget-onefile.spec
ISCC.exe packaging\installer.iss
```

Klasör düzeni öncesi geri dönüş:
`git switch -c geri-al checkpoint/pre-reorg-2026-11-22`
(etiket `0c07b84`). Ayrıntılı kalıcı notlar:
`AGENT-MEMORY.md` (yerel; `.gitignore`'da).

## Mimari kuralları (bozmadan değişiklik yap)
- **Tk tek thread.** Ağ işi `fetch_loop` thread'inde döner; sonuçlar `self.queue`'ya yazılır,
  `poll_queue` (root.after ~150–200 ms) ana thread'de tüketir. **Thread'den Tk widget'ına asla dokunma.**
- **Tray (pystray) callback'leri kendi thread'inde çalışır.** Tk'ye dokunanlar (`toggle_visibility`,
  `open_symbol_editor`, `exit_app`, `_tray_toggle_startup`) `root.after(0, ...)` ile ana thread'e taşınır
  (`_create_tray_icon`); sadece `refresh_now` (`threading.Event.set`) thread-safe olup doğrudan çağrılabilir.
- Her dış olay kuyruk üzerinden gelir: `self.queue` (fiyat verisi + offline bayrağı),
  `self.hotkey_queue` (kısayol olayları: `registered` / `unavailable` / `toggle`).
- **Güncelleme denetimi** ayrı bir daemon thread'de ağ isteği yapar; sonuç
  `root.after(0, ...)` ile ana thread'e taşınır. `update.json` en fazla 24 saatte
  bir tazelenir (`UPDATE_TTL`), böylece sessiz denetim günde 1 GitHub isteğidir.
- **`snapshot.json`** yalnızca ana thread'de (`apply_data`) atomik yazılır; açılışta
  `__init__` içinde `build_ui`'den önce okunur. İçeriği elle bozulmuş olabileceği
  için `load_snapshot` tüm sayıları ve grafik listelerini yeniden doğrular.
  Aynı fiyat paketi tekrar yazılmaz (`_snapshot_blob`).
- **Sıralama yalnızca görünümdür:** `cfg["symbols"]` elle sırayı korur;
  `_ordered_symbols()` `_view_symbols`'ü üretir. `_release`, sağ tık menüsü ve
  klavye daima `_view_symbols` kullanmalı; cfg indeksine göre satır açma.
- **Alarm state'i çalışma zamanındadır** (`_alarm_state`), config'e yazılmaz.
  `evaluate_alarm` eşik geçişinde bir kez olay üretir; koşul bozulunca sıfırlanır.
  Alarm, PÖ/PS fiyatını yalnızca hem global hem alarm ayarı açıksa kullanır.
- **Çizim önbelleği:** `_render_row` aynı anahtarla çağrılırsa hiçbir şey silmez;
  sparkline `_spark_cache` ile `PhotoImage` düzeyinde paylaşılır. `build_ui`
  iki önbelleği de temizler. Yeni çizim girdisi eklerken `_render_row` anahtarına
  eklemeyi unutma.
- **HTTP:** thread-local oturumlar — ana thread paylaşılan `_HTTP`'yi
  kullanır (testler `sw._HTTP.get` patch'ler), iş parçacıkları kendi
  Session'ını alır; `_HTTP_LOCK` yalnızca import uyumluluğu için duruyor.
  Yeni ağ çağrıları `requests.get` değil `_http_get` kullanmalı.
- Test kancaları: `SW_SCALE` DPI ölçeğini, `SW_DISABLE_TRAY=1` tepsiyi kapatır,
  `SW_INSTANCE_SUFFIX` mutex/olay adlarını ayırır (kurulu kopya açıkken duman
  testi çalıştırmak için). Üçü de yalnızca test amaçlıdır.
- Kapanışta bekleyen Tk zamanlayıcıları `cancel_after_events` ile iptal edilir;
  doğrudan tutulan `tk.Variable` referansları `release_tk_variables` ile root
  yok edilmeden bırakılır. Doğrudan `root.destroy()` yapan testler de önce bu
  iki yardımcıyı çağırmalı; aksi hâlde `invalid command name` / Variable GC
  gürültüsü geri gelir.
- **Piyasa profili:** `_phase_for` ABD için `market_phase`, BIST için
  `market_calendar.tr_phase`, kripto için 24/7 kullanır. Yeni bir borsa türü
  eklerken `exchange_profile` + `_phase_for` + `_market_summary` üçlüsünü
  birlikte güncelle; `pause_when_closed` `_market_active` üzerinden çalışır.
- **i18n:** Yeni bir kullanıcı metni eklerken Tk `text`/`label` otomatik
  çevrilir; `i18n._DIRECT` sözlüğüne İngilizce karşılığını ekle. Log/CLI ve
  config anahtarları çevrilmez. Varsayılan dil `tr` olduğu için testler korunur.
- **Karşılaştırma:** detay panelinde `compare_sym_var` boşsa endeks,
  doluysa izleme listesi sembolü; bench cache anahtarı `SEM:TF`. 1D'de liste
  sembolü için ağ isteği yok — mevcut spark kullanılır.
- **Tanılama:** `redact_config` portföy adet/maliyet ve alarm eşiklerini
  paketlemez; `diagnostics_info` saf fonksiyondur, test edilir.
- Döngüler `self.stop_flag` (threading.Event) ile durur; çıkışta thread'ler daemon olduğu için
  süreç sonlanır, kaynaklar (hotkey kaydı, mutex) serbest kalır.
- Tek örnek: `acquire_single_instance()` adlandırılmış mutex. İkinci kopya `--toggle`
  ise `TOGGLE_EVENT`'i, `--quit` ise `QUIT_EVENT`'i işaretler (`request_signal`),
  aksi halde sessizce çıkar. Ana kopya `signal_watch_loop` ile
  `WaitForMultipleObjects` üzerinden bu olayları `hotkey_queue`'ya aktarır.
- **Donmuş (exe) mod ayrımı:** `FROZEN` iken `ASSET_DIR` = `sys._MEIPASS` (ikon,
  README, LICENSE), kalıcı veri `DATA_DIR` = `%APPDATA%\StockWidget` (veya
  `SW_DATA_DIR`). Kaynak modunda `ASSET_DIR` = proje klasörü. Eski script yanındaki
  `config.json` ilk açılışta `migrate_legacy_config()` ile taşınır. Otostart
  komutu `app_launch_command()`: donmuşta exe, kaynakta `pythonw + script`.
- **Kurulum ve sinyaller:** Inno `PrepareToInstall` yükseltmeden önce
  `StockWidget.exe --quit` çalıştırır; `[UninstallRun]` aynısını yapar. `--quit`
  mutex'ten önce işlenir; çalışan kopya yoksa uygulamayı başlatmadan çıkar.
  `poll_queue` "quit" olayında `exit_app()` çağırıp `return` eder; `finally`
  bloğu `stop_flag` set edildiğinde `root.after` planlamaz (destroy sonrası
  `TclError` yok).
- Pencere gizleme tek yol: `hide_window()` (detay panelini de kapatır). `root.withdraw()`'ı
  doğrudan çağırma — açık detay paneli ekranda asılı kalır. Karttaki ✕ ve
  `WM_DELETE_WINDOW` `close_window()`'a bağlıdır: `close_to_tray` açık ve tepsi ya da
  global kısayol çalışıyorsa gizler, aksi halde `exit_app()` (pencere kaybolmasın).
- **Tema renkleri modül globalleridir.** `apply_palette(name)` bunları `globals()` ile
  yeniden bağlar; çizim kodu renkleri **çağrı anında** okuduğu için tema değişimi anında yansır.
  Yeni bir renk kullanacaksan önce `PALETTES` sözlüğüne anahtar ekle, sabit hex yazma.
- **Grafikler PIL ile çizilir** (`render_spark`): 4× süper-örnekleme + LANCZOS küçültme;
  `PhotoImage` referansları (`_row_photos`, `_chart_photo`) GC'ye karşı tutulur.
  PIL yoksa canvas çizimine düşülür (`PIL_AVAILABLE`).
- **Yoğunluk** satır içi dikey ölçüleri `ro()` (satır ölçeği) ile çarpar; yatay ölçüler `s()`
  kalır. Yeni satır içi dikey ofset eklerken `s()` değil `ro()` kullan.
- **Tanılama `sw.log`'a yazılır** (`setup_logging`); `pythonw.exe`'de stdout/stderr yoktur.
  Yeni hata yollarında `log.exception` / `log.warning` kullan, `print` kullanma.
- **Modern UI kiti:** diyalog kontrolleri `modern_button` / `modern_entry` /
  `modern_checkbutton` / `modern_scrollbar` sarmalayıcılarından geçer — hover
  vurgusu, odak halkası, koyu kontrol renkleri. Scrollbar ttk+clam kullanır
  (klasik tk.Scrollbar Windows'ta nativ çizip renkleri yok sayar); stil
  `_ensure_ttk_style` ile tek sefer kurulur, tema değişiminde `_TTK_READY`
  sıfırlanır. Checkbutton ise klasik tk'dir — selectcolor'u doğru uygular,
  ttk+clam göstergeyi beyaz bırakır (deneyle doğrulandı). Diyalog başlıkları
  `dialog_header` (kalın başlık + accent çizgi). tk.create_arc tam turu
  (±360°) çizmez — tek dilimli pastada oval kullanılır. Yeni diyalog kontrolü
  eklerken bu sarmalayıcıları kullan.
- **Ayarlar penceresi** (`open_settings_editor`): iki sütunlu gruplu kartlar, anında
  uygulama, altta Sıfırla/Kapat. Renkler modül globali olduğu için tema değişimi
  `_refresh_settings()` ile pencereyi `after_idle` yeniden kurar (`_build_settings`);
  yeni ayar eklerken `SETTINGS_DEFAULTS` + `load_config` doğrulaması + satır ekle.
  Widget'lar `cfg`'yi doğrudan okur; her değişiklik `save_config` ile diske yazılır.

## Veri ve API disiplini (ücretsiz endpoint, 429 riski)
- Sembol başına döngüde **1 istek**; semboller arasında 0.4 s bekleme.
- Aralıklar: piyasa açık 15 dk, kapalı 60 dk (Ayarlar'dan 5–30 / 15–120 dk);
  hata sonrası 90 s. HTTP 429 → `Retry-After` (60–3600 s; yoksa 300 s) beklenir
  ve kalan semboller atlanır. `pause_when_closed` açıksa piyasa
  kapalıyken hiç istek gönderilmez, yalnızca 60 s'de bir saat kontrol edilir.
- Endpoint: `query1.finance.yahoo.com/v8/finance/chart/{sembol}?interval=5m`
  + açık `period1`/`period2` (aktif işlem gününün 04:00–20:05 ET penceresi).
  `range=1d` piyasa öncesi saatlerde önceki seansa düşebildiği için kullanılmaz.
- `fetch_loop()` turu `_fetch_cycle()` içinde çalışır ve try/except ile sarılır:
  beklenmeyen bir hata veri döngüsünü kalıcı olarak durdurmaz.
- Yeni özellik eklerken istek sayısını artırma; mevcut yanıttaki alanları kullan
  (fiyat, önceki kapanış, para birimi, meta, timestamp serisi).
- İstisna: detay paneli zaman aralıkları (**1H/1A/1Y**) — yalnızca sekme ilk açıldığında
  1 istek (`fetch_series`), `_SERIES_CACHE` TTL 15 dk / 1 saat / 1 saat. 1G her zaman
  döngü verisinden çizilir. Sonuç thread'den `_res` kuyruğuyla döner, `render()` ana
  thread'de çağrılır; panel kapalıysa `_poll_results` kendini yeniden planlamaz.

## Bu oturumda eklenen/değişenler (kronolojik)
1. **Detay paneli** — satıra tıklayınca grafik + meta; tekrar tıklayınca kapanır; pencere gizlenince kapanır.
2. **Global kısayol: Ctrl+Alt+S** — `hotkey_loop()` ayrı thread'de `RegisterHotKey` +
   `PeekMessageW` (WM_HOTKEY = 0x0312); `MOD_NOREPEAT` desteklenmezse sade moda düşer;
   `PeekMessage` döngüsü 50 ms, çıkışta `UnregisterHotKey`.
   Sonuç `hotkey_queue` → `poll_queue` → `toggle_visibility()`.
   Kayıt başarısızsa Ayarlar penceresindeki kısayol etiketi "kaydedilemedi" olur (`_set_hotkey_hint`).
   Gizleme artık `hide_window()` üzerinden gider (detay paneli tutarlılığı).
3. **README** — kısayol özelliği, kullanım satırı ve sorun giderme notu eklendi.
4. **Thread güvenliği** —
   - Tray menüsü callback'leri (`_create_tray_icon`) artık `root.after(0, ...)` ile ana thread'e
     taşınıyor; pystray callback'leri tray thread'inde çalıştığı için doğrudan Tk çağrısı
     donma/çökme riski taşıyordu.
   - Sembol doğrulama (`do_add`) ayrı thread'de; sonuç `root.after` ile UI'a dönüyor — ana thread artık donmuyor.
   - `poll_queue` try/except/finally ile sağlamlaştırıldı: bir istisna kuyruk döngüsünü kalıcı durdurmaz.
5. **Doğruluk düzeltmeleri** —
   - Satır fiyatı artık `fmt_money` kullanıyor (para birimi tutarlı); `$` hardcoded değildi.
   - Boş sembol listesi "çevrimdışı" sayılmıyor (`fetch_loop`).
   - Çevrimdışıyken başarısız satırların fiyatı da soluklaşıyor (`apply_data`).
   - `acquire_single_instance` `CreateMutexW.restype` düzeltildi (64-bit HANDLE kırpılması).
6. **NYSE tatil günleri** — `market_holidays()` + yardımcılar (`_nth_weekday`, `_last_weekday`,
   `_easter`, `_observed`); `market_open()` tatil günlerini kapalı sayar.
7. **tools/legacy/toggle.vbs** — `taskkill /F` davranışı açıklandı (WM_CLOSE gizler, sonlandırmaz).
8. **Grafik zaman aralıkları** — detay paneline `1G / 1H / 1A / 1Y` sekmeleri
   (`TF_TABS`, `TF_LABEL`). 1G döngü verisinden; 1H/1A/1Y `fetch_series()` ile tembel
   çekilir (modül düzeyi `_SERIES_CACHE`, `TF_TTL`). Sonuç `_res` kuyruğu →
   `root.after(200, _poll_results)` → `render()`. Panel 300×398; grafik 140–202,
   eksen etiketleri 212; istatistikler 243–349; meta 381.
9. **Retry + ✕ davranışı** —
   - `set_tf` aynı sekmede hata aldıysa yeniden deniyor (erken dönüş yalnızca yüklü /
     yükleniyor durumlarında; hata varsa `_fetch_series` tekrar başlar).
   - Sağ üstteki ✕ artık `hide_window()` çağırıyor (çıkış değil, **tray'e gizle**);
     tam çıkış sağ tık → **Çıkış** veya tray menüsü → **Çıkış**.
10. **Grafik hover (belirgin)** — detay grafiğinde `<Motion>` ile en yakın nokta seçilir;
    parlak (ACCENT) dikey imleç + yatay seviye çizgisi + beyaz halkalı nokta ve grafiğin
    altında rozetli okuma çubuğu (zaman · büyük fiyat · renkli yüzde rozeti). 1G'de baz
    önceki kapanış, diğer aralıklarda serinin ilk noktası. Bunun için `fetch_quote`
    `spark_times` döndürür (kapanışlarla hizalı, 60 noktaya indirgenmiş); grafik
    geometrisi `_plot`'ta saklanır, eksen etiketleri `axislbl` ile gizlenir. `round_rect`
    artık `tags` alır; hover öğeleri `chov` etiketiyle tek seferde silinir.
11. **UI cila + kişiselleştirme** —
    - `PALETTES` + `apply_palette()`: Gece / Slate / Grafit / Açık temalar; sabit hex renkler
      `CARD`, `FG`, `RAISED`, `TRACK`, `MENU_BG`… globallerine taşındı.
    - Sağ tık menüsüne **Tema / Opaklık / Yoğunluk** alt menüleri; `config.json`'da
      `theme`, `opacity`, `density` saklanır (`load_config` doğrular).
    - `density=compact` → `ROW_H` 40, satır içi dikey ölçüler `ro()` ile ölçeklenir.
    - Fiyatlar `pick_mono()` ile tabular (Cascadia Mono/Consolas) yazı tipinde → rakam
      değişince zıplama yok. Rozetlerde ▲/▼ trend oku.
    - Satır alt satırında şirket adı (`_ellipsize` ile kısaltılır) ve göreli zaman
      (`_rel_time`, `_status_tick` 20 sn'de bir tazeler).
    - Sparkline ve detay grafiği `render_spark()` ile anti-aliased: gradyan alan dolgusu,
      ince grid, önceki kapanış kesikli çizgisi, yuvarlak uç noktası.
12. **Portföy modu** — `config.json`'da `positions` (`{sembol: {qty, avg}}`);
    `_portfolio_stats()` toplam değer / maliyet / günlük P&L hesaplar (fiyat `self.last`'tan).
    `_has_portfolio()` `_row_height()`'a s(26) ekler; ana kartta **Portföy** şeridi
    (`_draw_portfolio`, `pf` etiketi, `apply_data` → `_update_portfolio`).
    Düzenleme: sağ tık → **Portföy…** (`open_portfolio_editor`; boş satır = pozisyon silinir).
13. **Grafik paketi** — `fetch_quote`/`fetch_series` artık OHLC + hacim döndürür
    (`spark_ohlc`, `spark_volumes`; seride `ohlc`, `volumes`). `render_spark(volumes=...)`
    alt %22'de hacim çubukları; `render_candles()` mum grafiği; `downsample_ohlc()`
    en çok 70 muma indirger. Detayda sağ fiyat ekseni (`_draw_axis`; grafik x2'si
    s(28) daraltılır) ve sekme satırının sağında **mum/çizgi** düğmesi (`modebtn`,
    `DetailPanel.mode`).
14. **Altyapı** — `setup_logging()` → döndürülen `sw.log` (RotatingFileHandler, 200 KB×2);
    `poll_queue` hataları `log.exception`, fetch hataları `log.warning`.
    `tests/test_stock_widget.py` stdlib `unittest` (tatiller, fmt, palet, config, render,
    downsample); `.gitignore` + git deposu.
15. **Doküman tazeleme** — README baştan yazıldı: portföy, tema/opaklık/yoğunluk,
    mum/çizgi + hacim, hover okuması, tray/kısayol davranışı, `config.json` anahtar
    tablosu, gerçek dosya listesi, sınırlar ve sorun giderme. Kodla çelişen iki nokta
    düzeltildi: hacim çubukları **çizgi** modunda çizilir (mum modunda değil), seri
    seyreltme 1H/1A/1Y için 150, gün içi için 60 nokta. AGENT.md dosya listesi
    güncellendi; "iki sembol takip eder (ONDS, BRUN)" yerine `config.json`'dan gelen
    liste yazıldı (bugünkü varsayılan: AAPL, MSFT, NVDA, GOOGL, AMZN).
16. **Dağıtım / herkesin kullanabileceği sürüm** —
    - Exe/donmuş mod: `APP_NAME`, `APP_VERSION`, `FROZEN`, `ASSET_DIR`, `ICON_FILE`,
      `_data_dir()` (`SW_DATA_DIR` override), `DATA_DIR`/`CONFIG_FILE`/`LOG_FILE`,
      `migrate_legacy_config()`, exe'ye uygun `set_startup()`.
    - `--toggle` / `--quit` / `--version` / `--paths`; `TOGGLE_EVENT` + `QUIT_EVENT`
      isimli Win32 olayları, `signal_watch_loop` (`WaitForMultipleObjects`).
      İkinci kopya sinyal gönderip çıkar; `--quit` mutex'ten önce işlenir.
    - `poll_queue` "quit" olayını işler ve destroy sonrası `root.after` planlamaz.
      Tepsi başlatma hatası uygulamayı düşürmez (`_tray_run` loglar).
    - Paketleme: `packaging/StockWidget.spec` (PyInstaller onedir, `--noconsole`, ikon, sürüm),
      `packaging/installer.iss` (Inno Setup 6, kullanıcı bazlı `%LOCALAPPDATA%\Programs\StockWidget`,
      kısayollar, isteğe bağlı otostart, yükseltmede `--quit`, kaldırmada ayarları korur),
      `packaging/version_info.txt`, `tools/bump_version.py`.
    - CI/release: `.github/workflows/ci.yml` her push'ta test + PyInstaller;
      `release.yml` `v*` etiketinde portatif ZIP + kurulum paketini Release'e ekler.
    - `LICENSE` (MIT), README indirme-önce yeniden yazıldı, `docs/` ekran görüntüleri
      `tools/screenshot.py` ile üretildi.
    - GitHub'da `v1.0.0` etiketiyle Release #2 başarıyla yayınlandı; portatif ZIP'in
      SHA-256'sı indirilerek doğrulandı (`b1766a8e…`), kurulum paketi de aynı iş
      akışında üretildi.
    - Repo metadata: açıklama, homepage (`releases/latest`) ve topics API ile
      ayarlandı (`gh` gerekmeden, git kimlik bilgisindeki token kullanıldı).
    - Release ZIP düzeltmesi: `v1.0.0` asseti README/LICENSE içermiyordu (workflow
      düzeltmesi etiketten sonra geldi). Doğrulanmış exe bozulmadan ZIP'e
      `README.md`, `LICENSE` ve `docs/` eklendi; asset değiştirildi
      (`sha256:bc34995d…`). `Compress-Archive` (PS 5.1) ters eğik çizgi yazdığı
      için ZIP, `/` ayırıcı kullanan Python `zipfile` ile üretildi — ileride yerel
      paketlemede buna dikkat. CI'daki `pwsh` bu sorunu yaşamaz.
    - Doğrulama: 13 test, kaynak ve exe `--version`/`--toggle`/`--quit`, exe'nin
      `%APPDATA%` yerine `SW_DATA_DIR`'a config+log yazması, ISCC derlemesi.
      Kurulumun sessiz çalıştırılması bu makinede güvenlik ilkesi nedeniyle
      denenemedi; betik ISCC ile hatasız derlendi.
17. **Kurulum ön kontrolü + kısıtlı makine desteği** —
    - Bu makinede kurulumun sessizce ölmesinin nedeni bulundu: Inno, destek
      dosyalarını `%TEMP%`'e açamıyordu (`Error 5`). `TEMP`/`TMP` yazılabilir bir
      klasöre alınınca kurulum dosyaları kopyaladı; ancak setup sürecine
      Başlat menüsü klasörü, kısayol (`IPersistFile::Save`) ve HKCU yazımı
      politika ile engellendi (`Error 5`). Yani sorun betikte değil, ortamda.
    - `packaging/installer.iss`: `PrepareToInstall` artık `{app}` ve HKCU yazılabilirliğini
      deniyor; engellenmişse ham hata yerine Türkçe mesaj + portatif ZIP önerisi
      verip temiz çıkıyor (oluşturduğu boş klasörü siliyor). `[Icons]` girdileri
      `CanCreateShortcuts` / `CanCreateDesktopIcon` ile korunuyor: kısayol
      yazılamazsa kurulum düşmüyor, `ssPostInstall`'da bilgi kutusu çıkıyor.
    - Notlar: ISPP satır başındaki `#13#10`'ı preprocessor direktifi sanıyor;
      Pascal Script'te yerel `const` bölümü desteklenmiyor (`var` kullan).
    - README sorun giderme: `Error 5`, `%TEMP%` izni ve "kısayol oluşmadı ama
      kuruldu" başlıkları eklendi.
    - `Output/StockWidget-1.0.0-setup.exe` yeniden derlendi ve Release asseti
      değiştirildi (sürüm aynı; yalnızca kurulum betiği iyileşti,
      `sha256:14732457…`).
    - Portatif ZIP son hâli: repo dokümanlarıyla eşitlendi (`README.md`,
      `LICENSE`, `docs/*.md` + ekran görüntüleri), `sha256:64b9c458…`.
18. **Tek dosya (onefile) dağıtımı — v1.1.0'ın ana indirmesi** —
    - Ürün küçük bir widget olduğu için kurulum paketi ana indirme olmaktan
      çıkarıldı. Yeni sıralama: `StockWidget-<sürüm>.exe` (onefile, ana),
      `StockWidget-<sürüm>-setup.exe` (isteğe bağlı), `-portable.zip` (yedek).
    - `packaging/StockWidget-onefile.spec` eklendi (`EXE(...)` içine `a.binaries` /
      `a.datas`, `COLLECT` yok, `runtime_tmpdir=None`, `console=False`). Yerel
      derleme ~26 MB; `--version`, `--paths`, `--toggle`, `--quit` uçtan uca
      denendi. Onefile her açılışta `%TEMP%`'e açıldığı için ilk pencere birkaç
      saniye gecikir; README bunu açıkça yazıyor ve ZIP'i yedek gösteriyor.
    - `ci.yml`: onedir + onefile derlemesi ve iki exe için `--version` duman
      testi. `release.yml`: onefile derleme, `StockWidget-$V.exe` üretimi +
      sürüm doğrulaması, 3 asset yükleme.
    - `tools/bump_version.py` artık `packaging/installer.iss` içindeki `MyAppVersion`
      varsayılanını da günceller (UTF-8 BOM korunarak; BOM yoksa Inno Türkçe
      karakterleri bozar).
    - Not: onefile testinde "ikinci kopya" hatası görüldü; nedeni uygulama
      değil, önceki testlerden kalan bir `pythonw.exe`'nin mutex'i tutmasıydı.
      Test öncesi `Get-Process pythonw` kontrol edilmeli.
    - Not: penceresiz (`console=False`) exe'nin stdout'u PowerShell `&` ile
      **boş** gelir; sürüm doğrulaması `cmd /c` ile (çıktı yakalanarak)
      yapılmalı. `v1.1.0` Release'inin ilk koşusu tam bu yüzden düştü; etiket
      düzeltilmiş commit'e taşınıp yeniden atıldı.
    - README "İndir" tablosu yeniden sıralandı; tek dosya / kurulum / ZIP
      bölümleri, "Aç / kapa" tablosu ve Paketleme bölümü güncellendi.
    - `v1.1.0` yayınlandı (Release başarılı). Assetler:
      `StockWidget-1.1.0.exe` `sha256:e20f6860…` (22.3 MB),
      `StockWidget-1.1.0-portable.zip` `sha256:38e76062…` (README 136 satıra
      indirildikten sonra içindeki README yenilenip asset tekrar yüklendi),
      `StockWidget-1.1.0-setup.exe` `sha256:f0241530…`. İndirilen tek dosya
      exe'nin `FileVersion`/`ProductVersion` = 1.1.0 ve `--version` çıktısı
      doğrulandı.
    - Release ZIP'i `docs/` içermiyordu (workflow yalnızca README/LICENSE
      kopyalıyordu). `release.yml` artık `docs/` klasörünü de kopyalıyor;
      `v1.1.0` ZIP'i README + LICENSE + `docs/` ile yeniden üretilip asset
      değiştirildi. GitHub indirme CDN'i eski dosyayı önbelleğe aldığı için
      doğrulamada URL'ye `?t=<unix>` eklenmeli.
19. **README sadeleştirme** —
    - 300 satırlık README 136 satıra indirildi: indirme ve hızlı başlangıç öne
      alındı, özellikler tek liste, veri/ayar bölümleri kısaltıldı, sorun giderme
      7 ve sınırlar 4 maddeye indirildi. Teknik ayrıntılar AGENT.md'de kalıyor.
20. **Portföy düzenleyicisi yenilendi** —
    - Eski "kart + iki etiketli alan" düzeni yerine modern bir tablo: solda
      TOPLAM DEĞER / MALİYET / K/Z özet şeridi (accent çizgili), sütun başlıkları
      (SEMBOL / ADET / ORTALAMA / DEĞER / K/Z), satır ayırıcıları.
    - Satıra odaklanınca ya da fareyle üzerine gelince satır vurgulanır; ✕ ile
      satır temizlenir. Geçersiz sayıda alan kırmızı çerçeveyle işaretlenir ve
      satırda "geçersiz" yazar; Kaydet bu durumda kaydetmez.
    - Fiyatı olmayan sembolde "veri yok" gösterilir (eskiden maliyeti fiyat
      sayıp K/Z'yi 0 gösteriyordu). Toplam K/Z yalnızca fiyatı olan satırlardan
      hesaplanır; mutlak K/Z özetin alt satırında.
    - Uzun listeler 280 px'lik kaydırılabilir alanda (fare tekerleği + ince
      kaydırma çubuğu); pencere ekranın ortasında açılır. Enter = Kaydet,
      Esc = Kapat, Ctrl+S = Kaydet.
    - Duman testi (`build/pf_check.py`, git dışı): 4 sembolle kaydetme ve
      geçersiz giriş reddi; `build/pf_theme.py`: açık tema + 10 sembolle
      kaydırma. Ekran görüntüleri `build/pf-*.png`.
21. **Ayarlar penceresi (Faz 1)** —
    - Sağ tık menüsündeki Tema / Opaklık / Yoğunluk / otostart girdileri tek
      pencerede toplandı: **Ayarlar…** → iki sütunlu gruplu kartlar (Görünüm,
      Gelişmiş / Veri, Davranış). Değişiklikler anında uygulanır ve kaydedilir;
      altta **Sıfırla** (yalnızca ayarlar; semboller/portföy/otostart korunur)
      ve **Kapat**.
    - Yeni ayarlar: "Her zaman üstte", yenileme aralığı seçenekleri (açıkken
      5/15/30, kapalıyken 15/60/120 dk), "piyasa kapalıyken yenilemeyi durdur",
      "kapatınca tepsiye gizle" ve "konumu sıfırla". Eski menü alt menüleri
      kaldırıldı; Semboller/Portföy düğmeleri pencerenin altına taşındı.
    - `config.json` şeması: `always_on_top`, `refresh_open`, `refresh_closed`,
      `pause_when_closed`, `close_to_tray`. `load_config` bilinmeyen/bozuk
      değerleri varsayılana çeker (`_cfg_bool`, 1–1440 dk sınırı).
    - `fetch_loop` aralıkları artık `cfg`'den okur; kapalıyken duraklatma
      yalnızca 60 s'de bir `market_open()` kontrolü yapar (ağ isteği yok).
      Elle **Yenile** duraklatmayı bir kez aşar (`_force_refresh`).
    - ✕ / Alt+F4 `close_window()`: `close_to_tray` açık ve tepsi ya da kısayol
      çalışıyorsa gizler, aksi halde uygulamayı kapatır (pencere kaybolmaz).
    - Tepsi menüsüne de **Ayarlar…** eklendi; pencere gizliyken de erişilebilir.
    - Opaklık Canvas kaydırıcısı (dolgulu accent çizgi + topuz), switch'ler ve
      segment düğmeleri ortak görsel dilde; seçili segment accent alt çizgiyle.
    - Duman testi (`build/settings_check.py`, git dışı): tema/opaklık/aralık/
      topmost/duraklatma/kapatma/konum/sıfırlama; `build/loop_check.py`:
      duraklatma + elle yenileme (ağsız sahte `fetch_quote`). Görseller
      `build/settings-*.png`.
22. **Kart başlığında yenile düğmesi** —
    - ✕'nin soluna ⟳ eklendi; saat/piyasa noktası sola kaydı. Tıklama
      `refresh_now()` çağırır (duraklatmayı bir kez aşar), simge 0,9 s accent
      ile vurgulanır; hover accent, normalde DIM.
    - Simge üzerinde çift tıklama sembol düzenleyicisini açmaz
      (`_on_double_click` "current" etiketini kontrol eder).
    - Glif notu: `Segoe UI` bold U+27F3'ü tofu kutusu olarak çiziyor;
      `("Segoe UI Symbol", 11)` normal kullanılmalı.
23. **Tepsi simgesi düzeltmesi** —
    - Belirti: derlenmiş (onefile) exe'de tepsi simgesi hiç oluşmuyordu;
      `sw.log`'a `PermissionError: [WinError 5]` düşüyordu.
    - Neden: `pystray` → `ChangeWindowMessageFilterEx`. Bu çağrı yalnızca
      explorer yeniden başladığında simgenin geri gelmesini sağlar; başarısız
      olması simgeyi engellemez. Malwarebytes gibi güvenlik yazılımları imzasız
      exe'lerde bu API'yi engelleyebiliyor.
    - Çözüm: `_patch_tray_message_filter()` pystray'in fonksiyonunu sarıp
      `OSError`'ı yutuyor (tek satır info log). `_setup_tray` bunu simge
      oluşturmadan önce çağırıyor.
    - Tanı: `_log_tray_state()` 1,5 s sonra `tepsi simgesi: hazır` /
      `görünür değil` yazar. Doğrulandı: `tepsi simgesi: hazır`.
    - Not: aynı güvenlik yazılımı imzasız exe'nin `%APPDATA%`'ya yazmasını da
      engelleyebilir (config/log kaydedilmez); istisna eklenmeli. Kaynak modda
      sorun yok. Windows 11 yeni simgeleri **^** gizli alanına koyabilir.
24. **Piyasa öncesi/sonrası (PÖ/PS) verisi** —
    - URL'e `includePrePost=true` eklendi (`quote_url`). Ek istek yok.
    - Seans dışı fiyat artık `fullday*` alanlarından değil, **grafiği besleyen
      son 5 dk barından** okunur (`bar_session(ts)` barın ET saatine bakar:
      04:00–09:30 `pre`, 16:00–20:05 `post`). Böylece kart/detay fiyatı
      grafiğin bittiği noktayla birebir aynı olur; `fulldayPrice` seans sonrası
      işlemleri tam yansıtmadığı için kart kapanış fiyatında takılı kalıyordu.
      Değişim `fiyat / prev_close - 1` ile hesaplanır (grafik hover'ı da aynı).
    - Seans etiketi: `_update_status` önce `market_phase()` bakar; seans
      kapalıyken verideki `ext_session` varsa onu yazar (hafta sonu/tatilde de
      PS görünür, çünkü gösterilen fiyat seans sonrası veridir).
    - Görünüm: satır fiyatı ve rozeti seans dışı değeri gösterir
      (`PÖ ▼ -0,64%` / `PS ▲ +1,2%`); saat yanındaki nokta normal seansta
      yeşil, seans dışında amber, kapalıyken soluk; noktanın solunda PÖ/PS
      etiketi. Detay panelinde büyük fiyat + rozet seans dışı, alt satırda
      "son kapanış ... (...%)". Normal seans değerleri detayda kalır.
    - Ayar: `extended_hours` (varsayılan `true`), Ayarlar → VERİ.
      Kapatınca `fetch_quote(sym, False)` çağrılır ve rozet gizlenir.
    - `pause_when_closed` artık `market_active()` kullanır: seans dışı açıkken
      yenileme durmaz.
    - Test: `market_phase`, `market_open/active`, `bar_session`,
      `fetch_quote` son bar -> ext eşlemesi, `quote_url`, `SESSION_LABEL`.
    - 1G grafik: `range=1d` piyasa öncesi saatlerde önceki seansa düşebildiği
      için URL artık açık `period1`/`period2` kullanıyor
      (`session_epoch_range`: işlem günü 04:00–20:05 ET; 04:00 öncesi önceki
      işlem günü). Grafik canlı fiyatı ayrı nokta olarak eklemez; son bar neyse
      grafik ve kart onu gösterir. Eksenin sağ etiketi "şimdi" ya da son barın
      yerel saati.
25. **README sadeleştirme + yeni ekran görüntüleri** —
    - README'den "Kullanım", "Geliştirme", "Sorun çıkarsa" ve "Sınırlar"
      bölümleri kaldırıldı; komutlar AGENT.md'deki doğrulama bölümünde kalıyor.
      Detay paneli bilgisi Özellikler'e tek madde olarak taşındı.
    - `docs/ekran-ana.png` ve `docs/ekran-detay.png` gerçek veriyle yeniden
      üretildi: PÖ/PS rozetleri, "son kapanış" satırı ve 04:00–20:05 ET grafiği
      görünüyor. Üretici: `build/docs_shots.py` (geçici, `build/` gitignore'da;
      `_init_dpi` 2.0'a çekilip arayüz 2x yakalanıyor, açık zemine kompozit).
26. **Esc ile detay panelini kapatma** —
    - İstek: hisse grafiği açıkken Esc ile geri çıkılsın.
    - `DetailPanel` iki yere `<Escape>` bağlıyor: kendi penceresi ve
      `app.root` (ana kart odaktayken de çalışsın). İkisi de `_on_escape` →
      `close()`; handler `"break"` döndürür.
    - `close()` artık `app.root.unbind("<Escape>", self._esc_id)` ile root
      bağını temizler; panel açık değilken Esc hiçbir şey yapmaz. Ayar/sembol
      pencerelerinin kendi Esc bağları ayrı toplevel'da olduğu için etkilenmez.
    - Doğrulama: `build/check_escape.py` (geçici) — panelde Esc, kart odaklı
      Esc, kapalıyken Esc ve bağ temizliği: 4/4 geçti.
27. **Kısa geçiş animasyonları** —
    - İstek: geçişlere hızlı motion'lar.
    - Yeni yardımcılar (`stock_widget.py`): `anim_enabled()` (Windows
      `SPI_GETCLIENTAREAANIMATION`; sistemde animasyon kapalıysa hepsi atlanır),
      `ease_out()` (cubic ease-out), `blend_color()`, `run_anim()` (16 ms
      kareler, `alive()` ile iptal) ve `fade()`.
    - Detay paneli: açılışta 130 ms solma + 10 px yukarı kayma; kapanışta 90 ms
      solma + yarım kayma, sonunda pencere yok edilir (`close(animate=...)`;
      panel değiştirilirken animasyonsuz).
    - Sekmeler: etkin sekme vurgusu artık ayrı `tabpill` katmanı; 1G→1H gibi
      geçişte vurgu 130 ms'de eski sekmeden yenisine kayar.
    - Kart: göster/gizle 130/90 ms solma; `_fade_gen` sayacı ile hızlı
      toggle'larda eski animasyon iptal edilir.
    - Satır vurgusu: 90 ms renk geçişi; `_hover_gen` sayacı hızlı fare
      hareketinde eski animasyonu iptal eder.
    - Ölçüm (`build/check_motion.py`, geçici): panel açılış alpha 0.32→0.97
      (~150 ms, y 247→240), kapanış alpha→0 (~125 ms'de yok), sekme vurgusu
      x 28.9→55.0 (~160 ms), kart gizle alpha→0 + withdraw (~116 ms), kart
      göster 0.32→0.97 (~150 ms). Testler: 27/27.
28. **Kart rozetinin sol tarafındaki renk artığı** —
    - Belirti: yüzdelik rozetlerinin solunda koyu kırmızı/yeşil yarım daire
      kalıntılar; rozet metni kısalınca/genişleyince belirginleşiyordu.
    - Neden: `_render_row` rozet arka planını (`_round_rect`) satır etiketi
      vermeden çiziyordu; `c.delete(it["tag"])` bu şekilleri silmediği için
      her yenilemede eski rozet tuvalde kalıyordu (metin ve fiyat siliniyordu).
    - Düzeltme: rozet arka planına `tags=(it["tag"],)` eklendi; yenilemede eski
      rozet tamamen siliniyor.
    - Doğrulama: yeni `test_row_badge_cleared_between_refreshes` (eski kodda
      15 öğe, beklenen 9; düzeltmeyle 9) ve `build/check_badge.py` (geçici):
      yeşil +7.14% → kırmızı -3.61% yenilemesinde rozet solunda eski kodda
      16 artık piksel, düzeltmeyle 0. Testler: 28/28.
29. **Durum satırı istek zamanı yerine veri zamanı** —
    - Belirti: hafta sonu/tatilde Cuma'nın PÖ/PS barı tekrar geldiğinde kart
      "son güncelleme az önce" diyordu; kullanıcı fiyatların güncellenmediğini
      sanıyordu (istek başarılı, veri 2 günlük).
    - `fetch_quote` aynı yanıttan son 5 dk barının zamanını `bar_ts` olarak
      döndürür (ek istek yok); `SNAPSHOT_NUM_FIELDS`'a eklendi.
    - `apply_data`, `_data_ts`'i `bar_ts`/`quote_ts` en büyüğünden alır.
      Durum satırı `data_age_text()` ile: 20 dk'dan eski veri "son veri …",
      PÖ/PS penceresinde bar yoksa "işlem yok · son veri …" yazar.
    - Ayarlar'daki satır **Son veri** oldu; `i18n` TR/EN kalıpları eklendi.
    - Testler: `bar_ts` eşlemesi, yaş metinleri, snapshot roundtrip; toplam 139.
30. **Gece isteği duraklatma** —
    - ABD'de 20:05–04:00 ET (ayrıca hafta sonu/tatil) Yahoo yeni 5 dk barı
      vermez; eski davranışta `refresh_closed` ile gece boyunca boş istek
      atılıyordu (15 dk aralıkla ~64 istek).
    - `us_quiet_hours()` saf; `_fetch_cycle`, `night_pause` açık ve
      `_market_active()` False iken `PAUSE_POLL` döner (60 s, ağ yok).
      BIST/kripto açıksa `is_open` True olduğu için duraklama uygulanmaz.
    - Elle **Yenile** (`_force_refresh`) bir kez aşar. Varsayılan açık;
      Ayarlar → Veri → "Gece isteğini durdur".
    - Testler: pencere sınırları, hafta sonu/tatil, ağ çağrılmaması,
      elle yenileme.
31. **PÖ/PS yüzdesinin tabanı** —
    - Gerçek fiyatla karşılaştırma (stockanalysis.com): ONDS PÖ fiyatı 4,05
      doğruydu, ama kart **-4,26%** gösterirken site **+7,71%** gösteriyordu.
    - Neden: `ext_pct` bir önceki günün kapanışına (`prev` = 4,23) göre
      hesaplanıyordu. Seans dışı değişimin tabanı **son normal seans kapanışı**
      (`price` = 3,76) olmalı; siteler de böyle gösterir.
    - `fetch_quote` artık `ext_price / price - 1` kullanır; kart, detay,
      alarm ve hover aynı değeri görür. Ek istek yok.
    - Test: `test_extended_change_uses_last_regular_close` (4,05/3,76 → +7,71%).
32. **Portföy ve satır K/Z seans dışı fiyatı izlesin** —
    - Belirti: kart PÖ +8,24% gösterirken portföy rozeti Cuma'nın -11,86%
      değerinde kalıyordu; satır K/Z'si de son normal kapanışa göreydi.
    - `display_price()` (değer/K-Z için `ext_price`) ve `reference_close()`
      (günlük taban: seans dışında `price`, normal seansta `prev_close`)
      eklendi.
    - `_portfolio_stats`, `_portfolio_by_currency`, satır K/Z, portföy
      düzenleyici ve CSV aynı fiyatı kullanır; ek istek yok.
    - 1G grafik referans çizgisi/hover tabanı ve detaydaki "Önceki kapanış"
      satırı da aynı kuralı kullanır (`reference_close`,
      `previous_close_value`); PÖ'de 4,23 yerine 3,76 görünür.
    - Doğrulama: ONDS 4,07 → PÖ +8,24%, K/Z -53,2%; BRUN 3,90 → +9,55%,
      K/Z -85,6%; portföy rozeti +8,51% (ağırlıklı). Testler 154.
33. **Baştan sona denetim (2026-11-23)** —
    - Uçuştaki fetch, listeden çıkarılan sembolü geri getirince `apply_data`
      `KeyError` üretiyordu; `poll_queue` yakaladığı için o tur sessizce
      kayboluyordu. `_render_row` artık yalnızca `self.last`'ta kalan
      semboller için çağrılır; `ApplyDataRaceTest` eklendi.
    - EN arayüzde 6 metin Türkçe kalıyordu (boş takip listesi, geçerli ticker,
      sessiz saat uyarıları, portföy geçmişi başlığı, "karışık"). `_DIRECT`
      tamamlandı; `I18nTest` genişletildi.
    - Güncelleme denetimi GitHub API 403 (anonim kota) alınca "ulaşılamadı"
      diyordu. Artık önce `releases/latest` HTML yönlendirmesi okunur (API
      kotası yok, günde tek istek); API yalnızca yedek. Canlı doğrulandı: 1.1.0.
    - Denetim kapsamı: 158 test, ruff/mypy, UI matrisi, frozen smoke A/B/C,
      Inno derlemesi, manifest/bump/screenshot araçları, canlı 1H/1A/1Y,
      takvim profilleri, menü bağlantıları ve stockanalysis fiyat kontrolü.
34. **Kullanıcıya dönük kalan yolların denetimi (2026-11-23)** —
    - Tepsi menüsü: gerçek `pystray.Menu`/`MenuItem`, sahte Icon ile 17/17 —
      Ayarlar, Semboller, Portföy, Gruplar, Alarmlar, Odak, önceki/sonraki,
      Yenile, sustur/kaldır, otostart, göster/gizle, çıkış. Gerçek simge
      oluşumu ayrıca `sw.log` "tepsi simgesi: hazır" ile doğrulandı.
    - `--toggle` sinyali: kaynak kopya + `SW_INSTANCE_SUFFIX=togglesig`;
      ikinci kopya `--toggle` pencereyi gizledi, tekrar gösterdi; `--quit`
      birinci kopyayı temiz kapattı (6/6).
    - `set_startup`: sandbox HKCU anahtarında aç/kapat; değer
      `app_launch_command()` ile eşleşti, `startup_enabled()` doğru döndü,
      gerçek `Run\StockWidget` değeri değişmedi.
    - Sessiz kurulum/yükseltme/kaldırma (ayrı AppId/dizin sandbox): 1.0.9
      kurulumu → 1.1.0 yükseltmesi → kaldırma; hepsi exit 0, tek kaldırıcı,
      `DisplayVersion` 1.0.9→1.1.0, Run/kısayollar oluştu ve silindi.
      Gerçek kurulumun exe hash'i, masaüstü/Başlat kısayolları ve Run değeri
      değişmedi.
    - Bulgu/düzeltme: kaldırma boş `{app}` klasörünü bırakıyordu.
      `[UninstallDelete] Type: filesandordirs; Name: "{app}"` eklendi;
      sandbox testinde klasör tamamen silindi. Veriler `%APPDATA%`'da
      olduğu için ayarlar korunur.
35. **Ayarları sıfırlama onayı** —
    - Sıfırla, `SETTINGS_DEFAULTS` içindeki `alarms` ve `symbol_groups`
      anahtarlarını da sildiği için yanlışlıkla veri kaybı riski taşıyordu.
    - `_confirm_reset_settings()` eklendi: "alarmlar ve sembol grupları da
      silinir; semboller, portföy ve otomatik başlatma korunur" mesajıyla
      onay ister; Hayır'da hiçbir şey yapılmaz.
    - `reset_settings()` programatik/test yolu değişmedi. Metinler TR/EN;
      `ResetConfirmTest` iptal ve onay yollarını doğrular.
36. **Sembol ekleme düzeltmesi (2026-11-23)** —
    - Kullanıcı "küçük yazınca anlamıyor / hiç bulamıyor" dedi. Ölçüm:
      küçük harf zaten `clean_symbol()` ile büyütülüyordu; asıl kırılanlar
      `NASDAQ:AAPL` / `BIST:ASELS` (reddediliyordu), BIST sembolleri
      (`ASELS`, `BIM` → Yahoo 404) ve sınıf hisseleri (`BRK.B` → Yahoo
      `BRK-B` ister) idi.
    - `clean_symbol()`: borsa öneki (`NASDAQ:`, `NYSE:`, `BIST:` → `.IS`),
      sınıf hissesi noktası (`BRK.B` → `BRK-B`), boşluk temizliği.
      `symbol_candidates()` + `resolve_symbol()`: yalnızca ekleme sırasında,
      ilk biçim 404 ise `.IS` yedeği; başarıda ikinci istek yok. Hata türleri
      `format` / `notfound` / `network` olarak ayrıldı.
    - Ekleme akışı artık `root.after`'ı worker thread'den çağırmıyor
      ("main thread is not in main loop" RuntimeError'ı ekleme penceresini
      "doğrulanıyor…"da bırakabiliyordu); sonuç `queue.Queue` + `dlg.after`
      ile ana thread'de toplanıyor, 90 sn zaman aşımında düğme geri açılıyor.
    - Canlı doğrulama: `aapl`→AAPL, `asels`→ASELS.IS (2 istek), `BIST:asels`
      →ASELS.IS, `brk.b`→BRK-B, `NASDAQ:AAPL`→AAPL, `ZZZZZZ`→anlaşılır hata.
      Testler 167; `SymbolResolveTest` + genişletilmiş `HelperValidationTest`.
37. **v1.1.1 sürümü (2026-11-23)** —
    - 1.1.0'dan bu yana birikenler: sıfırlama onayı, kaldırmada boş klasör
      temizliği, denetim düzeltmeleri (yarış/EN/güncelleme yedeği), PÖ/PS ve
      1G referans tabanı, gece isteği duraklatma, sembol ekleme (borsa öneki,
      BIST `.IS` yedeği, `BRK.B`).
    - `python tools/bump_version.py 1.1.1`: `APP_VERSION`,
      `packaging/version_info.txt`, `packaging/installer.iss` güncellendi;
      README indirme örneği 1.1.1 yapıldı.
    - Doğrulama: 167 test, ruff/mypy, canlı GUI sembol ekleme; kurulu exe
      1.1.1'e güncellendi. Frozen smoke A/B/C 19:29'da 1.1.0 derlemesinde
      geçti; 1.1.1 derlemesinde 20:01'de Yahoo ConnectTimeout nedeniyle
      snapshot alınamadı (uygulama exit 0, çökme yok). Etiket `v1.1.1`;
      Release workflow'u onefile exe + portatif ZIP + kurulum paketi üretir.
    - `v1.1.1` yayınlandı (Release #5, CI #61 başarılı). Assetler:
      `StockWidget-1.1.1.exe` `sha256:54e10387…` (24.115.645 bayt),
      `StockWidget-1.1.1-portable.zip` `sha256:61fdc35d…` (24.797.773),
      `StockWidget-1.1.1-setup.exe` `sha256:faf6bb34…` (18.988.676).
      İndirilen exe'nin `--version`, `FileVersion` ve `ProductVersion`
      çıktısı 1.1.1; `SHA256SUMS.txt` üç dosyayla eşleşti; portatif ZIP
      README, LICENSE ve `docs/` içeriyor.

## Doğrulama (kod değişince çalıştır)
```bat
cd "C:\Users\<kullanıcı>\Projects\stock-widget"
python -m py_compile stock_widget.py
python -m unittest discover -s tests -t .
python tools\ui_matrix.py                  :: tema x yoğunluk x DPI (ağsız, traysiz)
set SW_SMOKE=1 && python stock_widget.py   :: 12 sn sonra kendini kapatır (duman testi)
python stock_widget.py --version
python stock_widget.py --toggle            :: çalışan kopyayı göster/gizle
python stock_widget.py --quit              :: temiz çıkış

:: paketleme (yerel)
python -m PyInstaller --noconfirm --clean --distpath dist-onefile packaging/StockWidget-onefile.spec
dist-onefile\StockWidget.exe --version
dist-onefile\StockWidget.exe --paths

:: donmus duman (tek dosya; %TEMP% altina acilir, ayarlari kirletmez)
python -m PyInstaller --noconfirm --clean --distpath build\test-snap --workpath build\work-snap packaging/StockWidget-onefile.spec
python tools\smoke_frozen.py   :: A: SW_SMOKE+snapshot+_MEI temizligi, B: --quit, C: ikinci kopya

python -m PyInstaller --noconfirm --clean packaging/StockWidget.spec
dist\StockWidget\StockWidget.exe --version
dist\StockWidget\StockWidget.exe --paths

:: kurulum paketi (Inno Setup 6 kuruluysa)
& "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" packaging/installer.iss
```

Onefile exe `%TEMP%`'e açıldığı için kısıtlı makinelerde test ederken
`$env:TEMP` / `$env:TMP` yazılabilir bir klasöre verilmeli. "ikinci kopya"
logu görülürse önce eski `pythonw.exe` / `StockWidget.exe` süreçlerini kapat.

`SW_DATA_DIR` ile ayar/log dizinini geçici bir klasöre alıp gerçek `%APPDATA%`
verisini kirletmeden test et:

```powershell
$env:SW_DATA_DIR = "$env:TEMP\sw_test"
python stock_widget.py
```

## Dayanıklılık turu (1.1.1 hazırlığı)

Kod denetiminde çıkan hatalar giderildi; her madde testle doğrulandı (77 test).

1. **Config artık çökemez.** `load_config` kök nesnenin `dict` olmasını, `theme`
   tipini, `x`/`y`/`opacity`/`refresh_*` sayısallığını, sembolleri (`clean_symbols`:
   büyük harf, tekrarsız, ≤20, regex) ve pozisyonları (`clean_positions`: sonlu
   `qty > 0`, `avg ≥ 0`) doğrular. Önceden `{"theme": []}` veya `[]` kökü
   `TypeError`/`AttributeError` ile açılışı tamamen engelliyordu.
2. **Atomik yazma + yedek.** `save_config` geçici dosya + `os.replace` kullanır,
   önceki iyi dosyayı `config.json.bak`'a kopyalar. `_read_config_file` bozuk
   dosyada `.bak`'a düşer ve o tur `.bak`'ı ezmez (`_CONFIG_FROM_BACKUP`).
3. **Takvim.** `market_holidays` artık **4 Temmuz**'u içerir; `is_market_holiday`
   yılbaşının 31 Aralık'a taştığı durumu komşu yılla yakalar; `early_closes`
   (şükran sonrası, 24 Aralık, 3 Temmuz) 13:00 ET'de seansı kapatır.
4. **Veri döngüsü ölemez.** `fetch_loop` → `_fetch_cycle` + try/except; 429'da
   `Retry-After` okunur ve kalan semboller atlanır (`_fetch_symbols`). Başarısız
   sembol diğerlerini durdurmaz.
5. **Veri tutarlılığı.** `fetch_quote`/`fetch_series` alanları `_to_float` ile
   normalize eder (string/None/sonsuz güvenli); `include_prepost=False` iken PÖ/PS
   barları grafiğe karışmaz; sparkline rengi PÖ/PS rozetinin rengini izler
   (önceden normal seans renginde kalıyordu).
6. **Portföy.** `_has_portfolio` string `qty` ile çökmez; farklı para birimleri
   toplanmaz, satırda "farklı para birimi" uyarısı çıkar.
7. **Pencere/DPI.** `virtual_screen()` + `clamp_to_screen()` tüm monitörleri
   kapsar; monitör sökülünce kart erişilemez yerde kalmaz. Gizlerken Ayarlar,
   Portföy ve Semboller pencereleri de kapanır.
8. **Detay paneli.** `series_ts` ile TTL sonrası sekme yeniden açıldığında seri
   tazelenir (README'nin vaadi artık doğru). `_SERIES_CACHE` 32 kayıtla sınırlı.
9. **Sembol ekleme.** `clean_symbol` + 20 sembol sınırı; ağ isteğinden önce
   biçim doğrulanır.
10. **Paketleme/CI.** Kurulum kısayolları `--toggle` geçirir (kapalıyken kısayol
    uygulamayı açar); `requirements.txt` sabitlendi; CI matrisi 3.11/3.12/3.13,
    `ruff`, `coverage` (≥40), `mypy`, `SW_SMOKE` GUI testi ve Inno Setup
derlemesi içerir;
    release `SHA256SUMS.txt` üretir.
11. **Temizlik.** Kullanılmayan `traceback` importu ve ölü `last_ok` kaldırıldı;
    `ruff check` temiz.
12. **Açılışta boş kart yok.** Başarılı her turdan sonra son fiyatlar
    `snapshot.json`'a atomik yazılır; `StockWidget.__init__` bunu `build_ui`'den
    önce okur. Dosya bozuk/elle değiştirilmişse sayısal alanlar ve grafik
    listeleri `load_snapshot` içinde yeniden doğrulanır (geçersiz mumlar atılır,
    `ext_session` yalnızca `pre`/`post`), yani bozuk snapshot da çökme nedeni
    olamaz. Sembol listesinden çıkarılanlar dosyaya yazılmaz.
13. **Güncelleme bildirimi.** Menüye "Güncelleme denetle…" eklendi; sessiz
    denetim açılıştan 6 s sonra yapılır ve `update.json` ile **günde en fazla 1**
    GitHub isteğine iner. Yeni sürüm varsa menü satırı "Yeni sürüm: x.y.z"
    olur; tepsi varsa sürüm başına yalnızca bir kez bildirim gösterilir.
    Elle denetim önbelleği atlar, sonucu (güncel / ulaşılamadı / indirilsin mi)
    iletişim kutusuyla söyler. Uygulama kendi kendine indirme yapmaz.
14. **onefile artıkları.** Donmuş modda açılışta `%TEMP%` altındaki 7 günden
    eski `_MEI…` klasörleri silinir; çalışan dizin (`sys._MEIPASS`) ve yeni
    klasörler korunur. Mutex alındıktan sonra çalıştığı için ikinci kopyayla
    yarışmaz.

Yeni testler: `ConfigRobustnessTest` (fuzz, BOM, kesik dosya, yedek kurtarma,
atomik yazma, yazma hatası), `HolidayCalendarTest` (2000–2100 özellik testi),
`QuoteParsingTest` (boş/bozuk yanıt, string fiyat, PÖ/PS filtresi, `Retry-After`),
`FetchLoopTest` (429, kısmi hata), `RowRenderTest` (spark rengi), `VersionSyncTest`,
`DetailSeriesTest`, `SnapshotTest` (roundtrip, bozuk dosya, alan temizleme),
`MeiCleanupTest` (yaş/çalışan dizin ayrımı), `UpdateCheckTest`/`UpdateCacheTest`
(sürüm karşılaştırma, önbellek TTL, sessiz bildirim).

Donmuş doğrulama (2026-11-20, `tools/smoke_frozen.py`): onefile `--version` →
`StockWidget 1.1.0`; **A)** `SW_SMOKE` exit 0 (~16 sn), `snapshot.json` yazıldı,
sahte eski `_MEI` klasörü silindi; **B)** `--quit` çalışan kopyayı ~3 sn'de
temiz kapattı; **C)** argümansız ikinci kopya sessizce çıktı, birinci yaşamaya
devam etti, sonra `--quit` ile kapandı. Not: `cmd /c` GUI uygulamayı beklemez;
`--quit` doğrulaması için `Start-Process`/Python `subprocess` ile bekle.

## Ücretsiz iyileştirme turu (main'e birleşti)

Geri dönüş noktası: `checkpoint/pre-free-pack-2026-11-20` (b91eb95).
Yeni özellikler `feature/free-pack` üzerinde geliştirildi ve 2026-11-20'de
`main`e fast-forward birleştirildi; dal silindi. Geri dönüş etiketi duruyor.

> Ayrıntılı, ajanlar için sözleşme düzeyi harita: **`docs/agent/AGENT-FEATURES.md`**
> (config şeması, fonksiyon girdi/çıktıları, `apply_data` sırası, render
> anahtarı, menü/kısayol kuralları, test kancaları, CI/release, geri alma).

1. **Alarmlar.** `cfg["alarms"]`: sembol başına `above`, `below`, `pct`,
   `extended`. `clean_alarms` doğrular; `evaluate_alarm` eşik geçişinde bir kez
   olay üretir ve koşul bozulunca sıfırlanır. Bildirim: tepsi (tek özet) + kart
   altında 60 s uyarı + satırda ◆. Sağ tık → "Alarm kur…" ilgili sembole odaklar.
2. **Veri tazeliği.** `snapshot.json`'dan gelen satırlar `stale` iken soluk ve
   altbilgide "önbellek · x önce"; canlı yanıtta düzelir. `quote_ts` ile detayda
   verinin gerçek saati; `market_state` ile PÖ/PS/ açık/kapalı etiketi.
3. **Sıralama ve kısayollar.** `sort_mode`: manual/change/symbol/value; elle
   sıra cfg'de korunur, görünüm `_view_symbols` ile türetilir. Satır sağ tık:
   yukarı/aşağı taşı, sembol/fiyat kopyala, Yahoo'da aç. F5/↑/↓/Enter/Esc.
4. **Performans.** Değişmeyen satır çizilmez (`_render_keys`), sparkline
   `PhotoImage` önbelleği (`_spark_cache`, 64 kayıt), aynı snapshot tekrar
   yazılmaz, `requests.Session` + kısa kilit. 429'a jitter; Retry-After artık
   HTTP tarihini de çözer. İstek sayısı değişmedi.
5. **Portföy.** Hedef fiyat + not (config, sağ tık ve düzenleyici), para birimi
   başına ayrı toplamlar (kart ve düzenleyici), kartta maliyet seçeneği,
   `portfolio_csv_rows` + UTF-8 BOM'lu `;` ayraçlı CSV dışa aktarma.
6. **Borsa farkındalığı.** Aynı Yahoo yanıtından `exchangeName`,
   `marketState`, `exchangeTimezoneName`, `regularMarketTime` okunur. ABD dışı
   bilinen borsalarda PÖ/PS rozeti bastırılır; seans/tatil takvimi hâlâ NYSE.
7. **Test/altyapı.** 78 → 96 test; `tools/ui_matrix.py` 5 ölçek × 4 tema × 2
   yoğunluk + alarm/portföy pencerelerini doğrular. CI: pip-audit (ayrı job),
   coverage eşiği 30, Inno sessiz kurulum/kaldırma testi, log artifact'i.
   Release: CycloneDX `sbom.json`. Dependabot yapılandırıldı ancak açık PR
   limiti 0 (depo tek dallı kalsın diye kapalı); güvenlik `pip-audit` ile
   izleniyor. Winget/Scoop şablonları ve `tools/render_manifests.py`.
8. **Bilinçli sınırlar.** Otomatik güncelleme indirme yok (yalnızca bildirim);
   ABD dışı borsa tatil takvimi yok; UPX/Nuitka denenmedi (AV/risk); SignPath
   başvurusu dış hesap gerektirir.

## Dal düzeni ve README (2026-11-20)

- `feature/free-pack` `main`e **fast-forward** birleştirildi, ardından silindi;
  tek dal `main`. Geri dönüş için `checkpoint/pre-free-pack-2026-11-20`
  etiketi duruyor. Uzak dalı silmek kullanıcıya bırakıldı.
- README, galeri denemesinden önceki yapısına döndürüldü (iki görsel + İndir +
  Hızlı başlangıç + Özellikler + Veri kaynağı + Ayarlar). İçerik güncel:
  alarm, sıralama, klavye, portföy (hedef/not/CSV), hacim + fiyat ekseni,
  `alarms` / `sort_mode` / `portfolio_show_cost` anahtarları.
- `tools/screenshot.py` sadeleştirildi: yalnızca `ekran-ana.png` ve
  `ekran-detay.png` üretir; veri sabit (ağ yok), widget topmost/backdrop altta,
  boş yakalamada mevcut dosya korunur; kısayol thread'i "registered" ile
  değiştirilir. Diğer üç görsel kaldırıldı.
- Not: push yalnızca kullanıcı isterse yapılır.
- **CI onarımı (2026-11-20):** `audit` işi `requests==2.32.5` + `pillow==11.3.0`
  pinlerinde 78 zafiyet buluyordu → `requests==2.34.2`, `pillow==13.0.0`
  (pystray sabit). Uygulama ve testler yeni sürümlerle doğrulandı (PIL çizimleri
  dahil). `build` işi, sessiz kurulum duman testinde sabit `StockWidget 0.0.0`
  beklediği için düşüyordu; artık derlenen `dist\StockWidget\StockWidget.exe`
  sürümüyle karşılaştırılıyor.
- Bağımlılık PR'ları kapalı: Dependabot `open-pull-requests-limit: 0`.

## Tüm paketler turu (main'e birleşti)

Geri dönüş etiketi: `checkpoint/pre-all-packages-2026-11-22` (f99e523).
`feature/all-packages` fast-forward ile `main`e alındı ve yerel/uzak dal
silindi; tek dal `main`.

1. **Portföy geçmişi.** `portfolio-history.json` günlük/para birimi başına
   toplam tutar; `record_history` aynı gün aynı toplamda yazmaz. Portföy
   penceresinde son 30 kayıt mini grafiği (`history_series` / `history_change`).
2. **Disk grafik önbelleği.** `series-cache.json`; `load_series_disk` TTL içinde
   belleğe alır, `save_series_disk` atomik yazar. Yeniden açılışta 1H/1A/1Y
   isteği gerekmeyebilir.
3. **Temettü/bölünme.** Aynı chart isteğinde `events=div,splits`; quote ve
   series verisine `dividends` / `splits` eklenir. Grafikte T/B işaretleri,
   detay alt satırında özet. Yeni istek yok.
4. **Alarm genişletmesi.** `profit` / `loss` (pozisyon maliyetine göre), sessiz
   saat (`quiet_*`), 1 saat susturma, `alarm-history.json`, hedef fiyata tek
   tıkla alarm. Detay grafiğinde sağ tıkla üst/alt alarm seviyesi; hedef,
   maliyet ve alarm çizgileri.
5. **Kart/UX.** Satırda pozisyon K/Z; odak modu ve Ctrl+←/→; sembol grupları
   (`symbol_groups`, `group_filter`) + menü filtresi; `Gruplar…` editörü.
6. **Piyasa profilleri.** `market_calendar.py`: ABD/BIST/kripto profilleri,
   BIST 10:00–18:00 TR (arife 13:00), 2024–2030 dini bayram tablosu, ₺ biçimi,
   çoklu piyasa özeti ve fareyle ayrıntı. `_market_active` duraklatmayı profillere
   göre yönetir; PÖ/PS yalnızca ABD'de.
7. **Tanılama.** `diagnostics_info` + `redact_config` (portföy/maliyet/alarm
   eşikleri gizlenir); Ayarlar → Tanılama paketi ZIP.
8. **TR/EN arayüz.** `i18n.py` Tk Label/Button/Menu/Canvas metinlerini çevirir;
   Ayarlar → Dil. Varsayılan `tr`. Log/CLI çevrilmez.
9. **Kalite/dağıtım.** CI: mypy (kademeli), coverage ≥40 (ölçülen ~56;
   unittest + UI matrisi),
   Inno 0.0.1→0.0.2 yükseltme testi, Sigstore `attest-build-provenance`
   (3 artifact). Testler 133; UI matrisi coverage'a dahil (~56%);
   5 ölçek × 4 tema × 2 yoğunluk + alarm/grup/portföy/ayarlar pencereleri.
10. **Regresyon düzeltmesi.** Row menüye Ayarlar/Semboller/Portföy/Gruplar
    eklendi; `is_us_exchange` artık `NGM`/`NCM`/Nasdaq katmanlarını ve
    `America/New_York` saat dilimini tanır. ONDS (NCM) ve BRUN (NGM) yeniden
    PÖ/PS alır; `exchange_profile` ile tek kaynak kural kullanılır.

Bilinçli sınırlar: BIST dini bayram tablosu yıllık güncellenir; generic borsa
profili ilk veriden sonra `marketState` kullanır; İngilizce arayüz kullanıcı
metinlerini kapsar (log/CLI hariç); SignPath/WinGet/Scoop yayını dış onay ister.

## 1.5.3 bakım ve tip turu (çalışma ağacı)

- `stock_widget.py` mypy kapsamına alındı; `pystray` için eksik stub sessizliği
  yalnızca bu pakete özel `ignore_missing_imports` ile açıklandı.
- İlk ölçümde 49 hata / 56 satır vardı: lambda geri çağrıları adlandırılmış
  fonksiyon/`functools.partial` biçimine çevrildi, koleksiyon ve kuyruklar
  tiplendi, `_plot`/tray Optional daraltmaları eklendi, Pillow eski sürüm
  erişimi `getattr` ile yazıldı.
- Saf veri/config/piyasa/haber sözleşmelerinde 58 üst düzey fonksiyon
  parametre/return annotation aldı. UI sınıfları ve iç içe callback'ler hâlâ
  büyük ölçüde untyped; sonraki aşamada `DetailPanel` ve `StockWidget` state
  alanları ayrı tur olmalı.
- Onefile exe'nin `--version` ile çok hızlı çıkması PyInstaller bootloader
  sürecinde takılabiliyor (eski derlemede de aynı); CLI kontrolü onedir ile,
  onefile davranışı `tools/smoke_frozen.py` ile doğrulanır.

## 1.5.3 modüler parçalama + hata onarımı (çalışma ağacı)

- `stock_widget.py` uyumluluk cephesi olarak korunur; testlerin ve eski ajan
  kancalarının kullandığı isimler buradan yeniden dışa aktarılır. Yeni saf
  modüller Tk import etmez: `config_store`, `formatting`, `market_time`,
  `net`, `portfolio_logic`, `quotes`; Win32 ekran yardımları ayrıca
  `win32_screen.py` içinde.
- Düzeltilen bloklayıcı/veri hataları: eksik `ctypes`/ekran importuyla açılış
  çökmesi; BIST/kripto barlarının NYSE PÖ/PS filtresiyle silinmesi; kısa veya
  liste olmayan Yahoo `timestamp` dizisinde `IndexError`; snapshot paralel
  grafik listelerinin kayması; `inf/nan` config sayılarıyla açılış çökmesi;
  boş sembol listesinin yeniden başlatmada varsayılanlara dönmesi.
- Düzeltilen dayanıklılık/güvenlik hataları: sıfır/negatif fiyat kabulü,
  Nasdaq yedeğinde 429'un assetclass denemelerini durdurmaması ve sessiz
  ayrıştırma hataları, CSV formül enjeksiyonu, uzak gelecek timestamp'lerin
  veriyi taze göstermesi, `redact_config` denylist yaklaşımı, snapshot/config
  atomik yazım yollarının ayrışması.
- `market_time.py` artık `zoneinfo` + `tzdata` kullanır; NYSE tatil ve erken
  kapanış takvimleri yıl bazında önbelleğe alınır. `tzdata==2026.2`
  `requirements.txt` içinde zorunludur.
- `clean_symbols([])` artık bilinçli boş listeyi korur; yalnız eksik/geçersiz
  config varsayılan sembollere düşer. Snapshot grafik listeleri uzunlukları
  uyuşmazsa kaydırılmaz, seri tamamen atılır.
- `mypy.ini` 15 modülü kapsar; CI coverage include listesi aynı sınırı
  izler. Son doğrulama: 266 unittest OK, Ruff OK, mypy 15 modül OK,
  UI matrix OK, coverage %61, `SW_SMOKE` source smoke exit 0,
  `python stock_widget.py --version` = `StockWidget 1.5.3`.
- Bilinçli kalan borç: UI sınıflarında parametre tipleri kademeli;
  `stock_widget.py` ~4.2k satır UI cephesi olarak büyük. Thread-local HTTP
  oturumları sonraki turda tamamlandı; `_HTTP_LOCK` yalnızca eski import
  uyumluluğu için durur.

## 1.5.3 veri/kontrol paketi (çalışma ağacı)

- **API sayaçları:** `net.HTTP_STATS` host sınıfı başına istek sayar
  (`yahoo/nasdaq/github/news/other`), 429 zamanını tutar. `api_stats.json`
  günlük persist; `merge_api_stats` tarih değişiminde sıfırlar. Ayarlar →
  Veri → API kullanımı ve tanılama paketi `api:` satırı.
- **Yenileme profilleri:** `refresh_profile` = auto/sakin/normal/aktif.
  Otomatik `2n/5` dakikaya yukarı yuvarlar (alt sınır 15, üst 45) — hiçbir
  zaman varsayılandan sık istek atmaz. "normal" manual `refresh_open`ı korur.
- **Hacim:** `widget_features.volume_spike` son bar/ortalama oranı; satırda
  sparkline altında silik mini bar + 2x üstü `H` rozeti. Render anahtarına
  son 4 hacim eklendi.
- **Yeni alarm türleri:** `vol_spike` (kat), `rsi_above/below` (1-99),
  `sma_cross` (işaret değişimi, `sma_sign` state ile tek bildirim).
  `alarm_sound` açıkken winsound SystemExclamation; tray notify zaten vardı.
- **Portföy dağılımı:** `portfolio_allocation` para birimi bazında normalize
  (kur dönüşümü yok); pencere sembol/grup çubukları, gizlilik ayarına uyar.
  `alloc_chart` = bar/pie: pasta modunda para birimi başına donut + gösterge,
  seçim config'e yazılır. Grafik renkleri `CHART_PALETTE` kategorik paletinden
  gelir — satır/ticker renklerinden (`symbol_colors`) bağımsız; sembol başına
  renk özelleştirmesi dağılım grafiğini etkilemez.
- **Watchlist profilleri:** `watchlists` config (max 10, ad ≤24 karakter);
  sağ tık → Listeler: değiştir/kaydet/sil. Değişimde odak sembolü listede
  yoksa odak kapanır.
- Doğrulama: 323 unittest OK, ruff OK, mypy 17 modül OK, UI matrix OK.

## 1.5.3 ticker modu + UI tip turu (çalışma ağacı)

- **Ticker modu:** `ticker_mode` config anahtarı; `build_ui` tek satır kayan
  yazıya geçer (`_build_ticker_ui`). Genişlik `s(560)`, yüksekliği
  `_ticker_height()` verir; liste/portföy/heatmap çizilmez (`_pf_y=None`).
  Zincir `_build_ticker_items` içinde kurulur: kısa listeler görüntüyü
  dolduracak kadar tekrarlanır; `_ticker_advance` her 40 ms'de sola kaydırır,
  soldan çıkan parça sağ ucun arkasına taşınır (çakışmasız sarma). İmleç
  penceredeyken (`_pointer_in_window`) veya pencere gizliyken kayma durur.
  Metin kartın yuvarlak köşelerine taşmasın diye iki uca yalnız metin bandını
  örten `tick_mask` şeritleri çizilir. Tıklama `_release` içinde
  `_ticker_symbol_at` ile parçaya çözülür ve detay açar; sürükleme hâlâ
  pencere taşımasıdır. Veri tazelenince zincir yeniden kurulur. Ctrl+T veya
  Ayarlar → Görünüm anahtarlar.
- **UI tip turu:** `sw_types.py` eklendi (`QuoteDict` total=False,
  `PositionDict`, `AlarmDict`); `quotes.fetch_quote/fetch_fallback_quote`
  artık `QuoteDict` döndürüyor. StockWidget/DetailPanel metodlarının
  **232/232'si** dönüş anotasyonlu; `None` ile başlatılan attribute'lar
  (`_detail`, `_editor`, `_plot`, `_drag_state` …) Optional tipleriyle
  açıklandı. Parametre tipleri kademeli borç olarak duruyor.
- Doğrulama: 301 unittest OK, ruff OK, mypy 17 modül OK, UI matrix
  (ticker dahil) OK; coverage eşiği korunuyor.

## 1.5.3 widget özellik paketi (çalışma ağacı)

- Yeni saf modül `widget_features.py` Tk import etmez: RSI/MACD/VWAP/ATR,
  getiri ve Pearson korelasyonu, heatmap renk karışımı, deterministik sembol
  rengi, ABD/BIST açılış-kapanış sayaçları. Hesaplar mevcut quote/snapshot
  serilerini kullanır; periyodik API isteği eklenmez.
- Detay paneli gün ve 52 hafta pozisyon çubuklarını korur; alt bilgide tek
  satır teknik özet (RSI/MACD/VWAP/ATR) ve tıklanabilir korelasyon bağlantısı
  vardır. `Korelasyon matrisi…` menü öğesi/panel bağlantısı görünür sembollerin
  gün içi getiri matrisini yerel olarak açar.
- Mini heatmap kartın altına tıklanabilir sembol karoları ekler; 10 sütunluk
  satırlar halinde boyutlanır. Ayarlar ve sağ tık menüsünden açılıp kapatılır.
- Sembol renk/etiketi: grup rengi korunur; satır sağ tık → Satır rengi ile
  sembol bazlı `symbol_colors` geçersiz kılması seçilir. Geçersiz renkler ve
  listede olmayan semboller config doğrulamasında atılır.
- Otomatik kenara dock varsayılan açıktır (`dock_snap`); kart bırakıldığında
  sanal ekran sınırına 28 ölçekli piksel içindeyse kenara hizalanır. Ayarlar →
  Davranış'tan kapatılabilir.
- Erişilebilirlik: `kontrast` yüksek kontrast teması ve `accessibility_large`
  büyük metin modu vardır. Büyük metin satır yüksekliğini ve satır fontlarını
  birlikte büyütür.
- Piyasa sayaçları ABD için ET ve BIST için İstanbul saatini ayrı hesaplar;
  piyasa noktası tooltip'ine açılış/kapanış süresi olarak eklenir. Erken
  kapanış ve tatiller mevcut takvim modüllerinden gelir.
- Config şeması yeni anahtarları doğrular: `heatmap_mode`, `dock_snap`,
  `accessibility_large`, `symbol_colors`. `mypy.ini` ve CI coverage include
  listesi `widget_features.py` içerir; saf modül sınır testi Tk yasağını
  denetler.
- `tools/ui_matrix.py` artık her ölçekte heatmap/büyük metin aç-kapa,
  korelasyon penceresi ve detay paneli duman testi de yapar.
- Son doğrulama: 288 unittest OK, Ruff OK, mypy 16 modül OK, UI matrix OK,
  coverage %69, `python stock_widget.py --version` = `StockWidget 1.5.3`.

## 1.5.3 dock ve menü sadeleştirme düzeltmesi (çalışma ağacı)

- Kenara dock yalnızca pencere gerçekten sürüklendiğinde çalışır; sıradan tıklama
  artık konum kaydetmez, `geometry` çağırmaz ve kenara yapışmayı tetiklemez.
- Snap hesabı tüm sanal masaüstü yerine imlecin bulunduğu monitörün çalışma
  alanını kullanır (`monitor_work_area`); görev çubuğu kenarı hesaba katılır.
- `Mini heatmap` ve `Büyük metin` sağ tık menüsünden kaldırıldı; kalıcı görünüm
  tercihleri yalnızca Ayarlar penceresinden değiştirilir. `Korelasyon matrisi…`
  bir eylem olduğu için menüde kalır.
- Snap yönü ayrıca düzeltildi: `clamp_to_screen` kenar dışına taşmayı serbest
  bıraktığı için uzak taşmalarda da yönlü eşik (`x <= vx + snap` vb.) uygulanır;
  `abs(...) <= snap` yalnızca kenara çok yakın bırakınca çalışıyordu.
- Doğrulama: 290 unittest OK, mypy 16 modül OK, UI matrix OK; kurulu exe güncellendi.

## 1.5.3 release doğrulaması (2026-12-09)

- Release öncesi `f1b3b9f`: README ticker/komut paleti/karşılaştırma maddeleri
  düzeltildi, ekran görüntüleri güncellendi, screenshot aracı haber rayını
  ağsız sahte veriyle doldurur oldu, `nul` shell artığı `.gitignore`'a alındı.
- Yerel doğrulama: 334 unittest OK; `build/test-snap` onefile frozen smoke
  A/B/C OK; onedir `--version` = `StockWidget 1.5.3` ve `--paths` OK; Inno
  compile `Output/StockWidget-1.5.3-setup.exe` OK. CI run `48311626183` success.
- `v1.5.3` annotated tag `f1b3b9f7758aaf222c0d2c93c6a75e4fba12e77b` üzerinde;
  Release run `48312463641` 2 dk 39 sn success. Public latest artık 1.5.3.
  Eski yerel `v1.5.0` tag'i release için pushlanmadı.
- Assetler: `StockWidget-1.5.3.exe` 24.735.574 bayt
  `sha256:94753d991fbfc4ebc82ccaf616659a74bfd63befc015d24c56e6f448f12df082`;
  `StockWidget-1.5.3-portable.zip` 25.476.616 bayt
  `sha256:86694aa941765334353ab423433fad724c9f9f301489b32011931faf34f0d477`;
  `StockWidget-1.5.3-setup.exe` 19.404.588 bayt
  `sha256:2b7e77a1d8e75f7cdd1953286bed211008511d05fa053ba518ed4593ddc3ea3a`.
- İndirme doğrulaması: `SHA256SUMS` 3/3 eşleşti; portable ZIP bütünlük testi
  ve README/LICENSE/docs içeriği OK; çıkarılan portable exe `--version` =
  `StockWidget 1.5.3`; onefile ve setup `FileVersion`/`ProductVersion` = 1.5.3;
  üç ana asset için Sigstore attestation `release.yml` signer workflow ile OK.

## Portföy CSV içe aktarma (çalışma ağacı)

- Portföy penceresinde ayrı **CSV içe aktar** ve **CSV dışa aktar** düğmeleri
  var. İçe aktarma mevcut dışa aktarım biçimini okur: UTF-8 BOM/Windows-1254,
  `;` ayraç, `Sembol;Adet;Ortalama;Hedef;Not` ilk beş kolon. Hesaplanan
  `Fiyat/Deger/Maliyet/KarZarar/GunlukDegisim` kolonları ve `TOPLAM` bölümü
  yok sayılır.
- `portfolio_logic.parse_portfolio_csv_text` saf parser'dır; en fazla 500 veri
  satırı ve 1 MB dosya kabul edilir. Nokta/virgül ondalık ve binlik grupları
  desteklenir. Yinelenen sembol, geçersiz adet/ortalama/hedef satır numarasıyla
  raporlanır; geçerli satırlar kullanıcı onayıyla içe aktarılabilir.
- Mod **birleştir/güncelle**'dir: dosyada olmayan mevcut pozisyonlar korunur,
  aynı semboller güncellenir. İçe aktarılan sembol izleme listesinde yoksa sona
  eklenir; 20 sembol sınırına takılanlar atlanır ve önizlemede bildirilir.
  Uygulama öncesi `askyesno` özeti gösterilir; iptal config'i değiştirmez.
- Başarılı içe aktarmada config atomik kaydedilir, ana UI yeniden kurulur,
  fetch döngüsü uyandırılır ve portföy penceresi güncel kayıtlarla yeniden açılır.
- Doğrulama: parser round-trip/hata testleri, birleştirme/iptal/sembol sınırı
  testleri, 339 unittest OK.

## Hızlı teknik hijyen: Tk timer ve Actions Node 24 (çalışma ağacı)

- Tk kapanış/test gürültüsünün kökü bekleyen `after` kayıtlarıydı: root destroy
  sonrası Tcl callback adı silindiği için `invalid command name` çıkıyordu.
  `cancel_after_events` Tcl `after info` listesini iptal eder; `exit_app` ve
  doğrudan destroy eden test teardown'ları bunu kullanır.
- İkinci gürültü Tk Variable nesnelerinin root destroy sonrası GC'ye kalmasıydı.
  `release_tk_variables` doğrudan widget sahibindeki Variable referanslarını
  root canlıyken bırakır. Sonuç: unittest ve UI matrix çıktısında
  `invalid command name` = 0, `main thread is not in main loop` = 0.
- GitHub Actions Node 20 deprecation için en küçük Node 24 major hattı seçildi:
  checkout v5, setup-python v6, upload-artifact v6, attest-build-provenance v4,
  action-gh-release v3. Kullanılan input adları upstream `action.yml`
  dosyalarında doğrulandı; workflow'lar GitHub-hosted runner kullandığı için
  runner >=2.327.1 gereksinimi karşılanır.
- Doğrulama: 340 unittest OK, ruff OK, mypy 19 dosya OK, UI matrix OK,
  workflow YAML parse OK.

## Backup/restore (çalışma ağacı)

Settings → Gelişmiş kartına tam kullanıcı verisi yedekleme/geri yükleme eklendi.
`config_store.build_backup_payload` şema versiyonlu JSON üretir (`backup_version: 1`);
config, portföy geçmişi, alarm geçmişi ve API sayaçlarını taşır. `snapshot.json`
yeniden üretilebilir fiyat önbelleği olduğu için bilinçli olarak yedekte yoktur.
`parse_backup_payload` yedeği strict doğrular ve config'i `normalize_config` üzerinden
mevcut şemaya indirger; böylece eski/eksik anahtarlar güvenli varsayılanlarla açılır.

Geri yükleme kullanıcı onayı ister. Onay sonrası mevcut durum `DATA_DIR` altında
`backup-before-restore-YYYYMMDD-HHMMSS.json` güvenlik kopyasına yazılır; bu yazma
başarısızsa geri yükleme başlamaz. Config, portfolio history, alarm history ve varsa
API stats ayrı atomik dosyalarla yazılır. Config yazılamazsa history/alarm/API dosyalarına
dokunulmaz ve runtime state değiştirilmez. Başarılı yüklemede alarm runtime state temizlenir,
eski config'e bağlı diyalog/detay pencereleri kapatılır; `build_ui`, `_restore_position`,
`refresh_now` ve settings refresh çağrılır. Dosya boyutu 5 MB ile sınırlıdır; yanlış app/version/config bölümü reddedilir.

Sınırlar: multi-file restore atomik değildir (tek dosya atomicity vardır; config yazılıp
history yazılamazsa uyarı gösterilir). Yedek portföy/sembolleri içerdiği için tanılama
paketinden farklı olarak gizli kullanıcı verisidir ve yalnızca kullanıcının seçtiği
konuma kaydedilir. Testler: payload roundtrip/reject, başarılı restore + safety copy,
iptalde state korunması. Tk Variable temizliği artık DetailPanel benzeri küçük özel
nesne ağaçlarına da derinlik sınırlı iner.

## Portföy derinliği: nakit/temettü/realize (çalışma ağacı)

İlk derinlik dilimi manuel defter modelidir; broker/FX entegrasyonu yoktur.
`positions[sym].currency` isteğe bağlı explicit para birimidir; yoksa quote
para birimi kullanılır. `cfg["cash"]` para birimi başına nakit bakiyesi,
`cfg["dividends"]` pozitif tutarlı temettü kayıtları ve `cfg["realized"]`
pozitif/negatif realize k-z kayıtları taşır. Hareket şeması
`date/symbol/amount/currency/note`; `clean_cashflow_entries` tarih, para birimi,
tutar ve 500 kayıt sınırını doğrular. FX çevirisi bilinçli yapılmaz:
`portfolio_extras_totals` her para birimini ayrı kovada toplar.

Portföy penceresindeki **Nakit/Hareket…** düğmesi nakit satırlarını ve
temettü/realize defterini düzenler. Listbox sırası yerel `flows` listesiyle
birebir korunur; silme index eşlemesi buna dayanır. Kaydetmede config normalize
edilip atomik yazılır. CSV import artık `ParaBirimi` kolonunu position explicit
currency olarak korur; allocation ve `_portfolio_by_currency` para birimini
`position_currency` üzerinden seçer. Açık pozisyon piyasa değeri ile nakit/defter
toplamı bilinçli birleştirilmez; maliyet/k-z anlamı bulanıklaşmasın diye ayrı
sunulur. Backup config'i bütün olarak taşıdığı için bu alanlar yedek kapsamındadır.

## Fundamentals panel (çalışma ağacı)

Detay grafiği sağ tık menüsüne **Temel veriler…** eklendi. Panel kullanıcı açmadan
istek yapılmaz; ana fiyat döngüsüne ek periyodik istek yoktur. `fetch_fundamentals`
Yahoo `v10/finance/quoteSummary/{symbol}` kullanır ve `price,summaryDetail,
defaultKeyStatistics,assetProfile,financialData` modüllerini ister. Böylece sektör/endüstri
için gerekli `assetProfile` gerçek fetch yolunda da bulunur. Sembol ve crumb URL query
encodinginden geçirilir. Bu uç crumb istediği için `yahoo_crumb` önce `fc.yahoo.com`
cookie'si ve `v1/test/getcrumb` alır, 30 dk yeniden kullanır; crumb/cache erişimi kilitlidir.
401/403'te crumb bir kez yenilenir. Başarılı veri 6 saat `_FUNDAMENTALS_CACHE`'te,
hata 10 dakika `_FUNDAMENTALS_FAIL_CACHE`'te tutulur; maksimum 32 başarılı kayıt.

`fundamentals.py` saf parserdır. v7 quote response ve quoteSummary şekillerini tolerate
eder; Yahoo `raw/fmt` wrapperlarını çözer. v7 `dividendYield` yüzde puanı
(0.31 = %0,31), quoteSummary raw alanı ise orandır (0.0031 = %0,31); parser endpoint
anlamını heuristic yerine açıkça kullanır. Bozuk/non-dict `price` modülü parserı çökertmez.

## UI type annotation tamamlama (çalışma ağacı)

`stock_widget.py`, `dialogs.py`, `detail_panel.py` ve `menus.py` içindeki tüm
fonksiyon/metot imzaları parametre ve dönüş annotation'ına kavuşturuldu; AST ölçümü
dört dosyada eksik imza sayısını 0 verir. Mekanik geçişte belirsiz yerlerde açık
`Any` kullanıldı; bu bilinçli bir ara katmandır, tip silme değildir. Annotation
sonrası mypy'ın görünür hale getirdiği gerçek sözleşme hataları düzeltildi:
opsiyonel renk/fiyat/süre parametreleri `| None`, sembol hareket indeksleri `int`,
grafik rengi `str`, refresh profili `str`, root/fade widget tipleri Tk/Toplevel
ayrımı, `apply_data` offline None toleransı ve Control-S handler'larının gerçek
`break` döndürmesi. 353 unittest ve targeted mypy/ruff temiz.

## Modüler parçalama dilimi (çalışma ağacı)

Üç büyük UI dosyasından bağımsız sorumluluklar ayrıldı:

- `stock_widget.py` → `rendering.py` (PIL sparkline/mum üretimi) ve
  `data_transfer_ui.py` (CSV + backup/restore dosya akışları).
- `dialogs.py` → `dialogs_cashflow.py` (nakit/temettü/realize defteri),
  `dialogs_allocation.py` (dağılım grafiği), `dialogs_correlation.py` (korelasyon)
  ve `dialogs_palette.py` (komut paleti).
- `detail_panel.py` → `fundamentals_ui.py` (temel veri penceresi) ve
  `detail_news_ui.py` (haber rayı çizimi).

Bağlama deseni korunur: modül fonksiyonları ilk parametre olarak widget/panel
örneğini alır ve ana sınıfa metot atanır. `stock_widget` eski uyumluluk cephesini
bozmaz; `render_spark`, `render_candles`, CSV/backup metotları ve parser adları aynı
yerden erişilebilir. `data_transfer_ui` path/sürüm ve test patch noktalarını import
zamanında kopyalamaz, `_swm()` ile çağrı anında okur. `render_spark`'ın tema bağımlı
referans çizgisi rengi artık açık `dim_color` parametresidir; DetailPanel güncel
tema rengini geçer. Extraction sonrası bulunan gerçek hata da düzeltildi:
fundamentals worker thread'i artık panel örneğini `args=(self,)` ile alır.

Bu dilim dosyaları küçük hedefe indirmez; büyük monolitleri sıfırlama iddiası yoktur.
Ama yeni özellikler artık monolitlere eklenmek yerine ayrı modüllerde durur ve mevcut
mimari sınır testleri genişletildi. Sonraki büyük parçalama adayları: system/update/
startup entegrasyonu, detay grafik etkileşimi ve ayarlar editorünün grup kurulumu.

### Final doğrulama (2026-12-09 çalışma ağacı)

- 354 unittest OK; Tk `invalid command name` ve `main thread is not in main loop` sayacı 0/0.
- Ruff OK; mypy 28 kaynak dosyada temiz.
- UI matrix OK; matris gürültü sayacı 0/0.
- `SW_SMOKE` exit 0; `--version`/`--paths` çalışıyor.
- CI/release workflow YAML parse OK; `git diff --check` temiz.
- Modül sınır testi artık `fundamentals` ve `rendering` saf modüllerini de Tk importu
  açısından denetliyor; worker queue regression testi var.

## Review hardening düzeltmeleri (2026-12-11 çalışma ağacı)

Kod incelemesinde bulunan release bloklayıcıları düzeltildi:

- Restore yazma sırası değişti: config yazılamazsa portfolio history, alarm history ve
  API stats dosyaları artık yazılmaz. Restore sonrası `_alarm_state`/alarm mesajı
  temizlenir ve eski config'e bağlı açık diyalog/detay pencereleri kapatılır.
- Backup okuma `RecursionError` yakalar; `created_at` ISO parse ve 64 karakter,
  `app_version` 40 karakterle sınırlıdır.
- Fundamentals gerçek fetch yolu v10 quoteSummary oldu; sektör/endüstri artık test
  fixture'ında değil üretim endpoint'inde de vardır. Sembol/crumb query encoding
  yapılır, crumb ve cache erişimi kilitlidir, 10 dk negative cache vardır.
- Parser non-dict `price` karşısında güvenli; dividend yield endpoint semantiğiyle
  normalize edilir, `>1` heuristic kaldırıldı.
- CSV import geçersiz para birimini hata olarak raporlar; qty/avg/target için
  1e12 üst sınırı CSV parser ve `clean_positions` tarafında ortaktır.
- Korelasyon penceresi `<Destroy>` state temizler. `rendering.py` Pillow yoksa
  `AttributeError` yerine açık `RuntimeError` verir ve saf modül annotation'ları
  güçlendirildi.
- README 1.6.0 örneği ve yedekleme/nakit/temettü/realize/fundamentals kullanıcı
  özellikleriyle güncellendi.

Yeni regression testleri: restore config-write failure ordering, alarm-state reset,
metadata doğrulama, quoteSummary malformed price, URL encoding + assetProfile fetch,
negative cache, invalid currency/magnitude, derin JSON `RecursionError` reddi.
Son doğrulama: 361 unittest OK (Tk gürültü sayacı 0/0), UI smoke 11/11, UI matrix OK,
Ruff OK, mypy 28 kaynak dosyada temiz, compile/diff-check/YAML parse OK. One-file
derleme tamamlandı ve frozen smoke A/B/C senaryoları OK. Canlı tek seferlik AAPL
quoteSummary doğrulaması sektör/endüstri dahil veri döndürdü (periodik istek yok).

## Review hardening turu 2 (2026-12-12 çalışma ağacı)

İkinci kod incelemesi bulguları düzeltildi:

- `DetailPanel._poll_results` artık `_handle_result` ile sonuç başına try/except
  uygular; tek bir bozuk sonuç poll döngüsünü öldürmez. Seri verisi
  `dict + closes` doğrulaması olmadan cache'e yazılmaz; kapanmış panelde
  `after` yeniden planlanmaz ve `TclError` yutulur.
- Haber tercih değişimi (`company_only`) `_news_gen` sayacı artırır; eski
  nesilden gelen iş parçacığı sonuçları düşürülür. Boş ama geçerli sonuç
  "haber yok", `None`/bozuk sonuç hata durumu olarak ayrışır (eski veri korunur).
- `close()` bekleyen `_poll_after`/`_news_after` zamanlayıcılarını iptal eder.
- Mum grafiği hover'ı artık tarih/saat gösterir: `chart_math.downsample_ohlc_with_times`
  indirgeme kovalarının zaman damgalarını korur (eski `downsample_ohlc` imzası değişmedi).
- Benchmark çizimi `None` kapanışları filtreler; temettü/bölünme işareti araması
  `bisect` ile O(log n).
- `_open_news` yalnızca `http(s)` şemalarını açar.
- Haber rayında başlıksız ilk öğe sonrası görünen ilk öğe doğru "lead" stili alır
  (görünür indeks sayacı).
- Komut paleti: aynı satıra tekrar hover yeniden render tetiklemez; boş sonuçta
  Down tuşu seçimi -1'e indirmez.
- `DetailPanel` Tk değişkenleri panel penceresine bağlanır; kullanılmayan
  `_closing` ve PIL importları temizlendi.
- i18n eksikleri: "Grafiği sıfırla", "Karşılaştırma hedefi", "Log ölçek",
  "Pozisyonlar…", "Dağılım…", "Miktarı gizle", "1 saat sustur", "Susturmayı
  kaldır", "Mor", "Portföy pozisyonları", "Sembol ekle / çıkar" + dinamik
  desenler (`Endeks (%s)`, `Endeksle karşılaştır (%s)`, `%s detay`,
  `Temel veriler · %s`, `Sil:`, `Hedef:`, `Not:`, `son kapanış`).
- UI smoke `_app()` artık `fetch_loop`'u örnek özniteliğiyle gölgeler — duman
  testi ağ isteği başlatmaz; palette testi adlandırması düzeltildi.

Gözden geçirme sırasında iki bulgu yanlış pozitif çıktı ve bilinçli olarak
uygulanmadı: Tk olayları üst widget'a yayılmadığı için palette çift-çalıştırma
yok ve `<Destroy>`/`<Escape>` `"break"` eksikliği kök bağlama ulaşmıyor
(`bindtags` doğrulandı). `#ffffff` aksan üstü metin rengi bilinçli sabit —
`dialogs.py` ile aynı konvansiyon, açık temada kontrastı korur.

Doğrulama: 361 unittest OK, ruff OK, mypy 28 dosyada temiz.

## Tanıtım varlıkları (2026-12-13 çalışma ağacı)

- README'ye İngilizce özet bölümü eklendi (indirme, özellikler, veri kaynağı);
  Türkçe doküman aynen korunuyor.
- `tools/record_demo.py` ile `docs/demo.gif` üretildi ve README başına gömüldü
  (palet → NVDA detay → 1A/1Y → mum + hover → kapanış; ~13 s, içerik
  birleşimine kırpık, SW_SCALE=1.0 resize'sız). README'deki sabit PNG
  görselleri kaldırıldı — tek görsel GIF; `ekran-*.png` dosyaları
  `social_preview.py` girdisi olarak repoda kalır.
- `tools/social_preview.py` ile `docs/social-preview.png` (1280x640) üretildi;
  GitHub API'si sosyal önizleme yüklemeyi desteklemez, Settings'den elle seçilir.
- Repo konuları genişletildi: borsa, bist, trading, investing, finance,
  system-tray, windows-app, stock-ticker eklendi.

Doğrulama: `python tools/record_demo.py` ve `python tools/social_preview.py`
temiz çalışır; kod değişikliği yok.

### Saydam zemin turu (2026-12-13)

- Ekran görüntüleri ve demo GIF artık saydam zeminli: `screenshot.key_out_backdrop`
  düz backdrop rengini mesafe-bazlı alfa kanalına çevirir (chroma-key);
  `hi`/`lo` eşikleri yumuşak kenar verir. GIF tek bit alfa istediği için
  yarım tonlar ikilileştirilir ve palette index 254 `transparency` olarak yazılır.
- Pillow tuzakları (deneyle doğrulandı): `out.palette = q.palette` ataması
  convert/save'de uygulanmaz — `putpalette` zorunlu; `quantize` varsayılanı
  Floyd-Steinberg dithering'dir, ürün çekiminde `dither=Image.Dither.NONE` şart;
  PIL'in GIF kare extraction'ı disposal compositing'i eksik uygular — kalite
  kontrolü tarayıcıda yapılmalı, PIL çıktısına güvenme.
- `record_demo.py` kayıtta `optimize=False` + `disposal=2` kullanır: kareler tam
  boyut, saydam bölgeler birikim yapmaz.
- Pencere gölgesi/border'ı kapalı opak halkadır ve backdrop'u içeride hapseder
  (flood-fill ulaşamaz, beyaz çerçeve sanılır). Çözüm: yakalamayı pencere
  rect'ine sıkı kırpmak (pad ~1px) — halka tamamen kesilir. Hem `screenshot.py`
  hem `record_demo.py` böyle çalışır; kayıt SW_SCALE=1.0'da yapılır çünkü
  resize interpolasyonu metin kenarlarını bozar.

### Özel Scoop bucket (2026-12-13)

- ScoopInstaller/Extras reddedildi (100 star / 50 fork şartı); çözüm: ana repo
  kendisi bucket. `bucket/stockwidget.json` repoda durur, kullanıcı
  `scoop bucket add stockwidget https://github.com/ArifKemal/StockWidget` ile ekler.
- `packaging/scoop/stockwidget.json.in` şablonuna `autoupdate.hash` eklendi —
  release'in SHA256SUMS.txt dosyası sha256sum formatında, scoop excavator
  hash'i otomatik çıkarır.
- `release.yml` son adımı: render edilen scoop manifestini `bucket/` altına
  kopyalar, değişiklik varsa `[skip ci]` ile main'e pushlar (github-actions bot
  kimliği). Böylece her tag'de bucket kendiliğinden güncellenir; excavator
  kurmaya gerek yok. Push main ilerlediyse fail eder — elle senkronla.
- Winget için `microsoft/winget-pkgs` singleton kabul etmez: manifest üç
  dosyaya bölünür (version / defaultLocale / installer), her birine kendi
  schema header'ı yazılır. İlk submission'da CLA imzası gerekir:
  PR'a `@microsoft-github-policy-service agree` yorumu.

### Bucket inceleme düzeltmeleri (2026-12-14)

- Scoop `autoupdate.hash` şemasına `type` alanı **deprecated** (hex uzunluğundan
  otomatik belirlenir; sha256sum formatı nativ) — manifest ve şablona eklenmedi,
  eklendiyse geri alınmalı.
- `release.yml` bucket adımı: her git komutunun exit kodu ayrı denetlenir
  (add/diff/commit/push); `git diff --cached --quiet` kodu >1 gerçek hatadır.
- README'de scoop komutu aktif, winget komutu "incelemede" olarak ayrıştırıldı —
  kullanıcı henüz yayında olmayan winget paketini deneyip hata almasın.

### RSI Wilder düzeltmesi + teknik gösterge şeridi (2026-12-14)

- `rsi()` Cutler (basit ortalama) varyantıydı ve endüstri standardından sapıyordu
  (örnek seride ~12 puan). Artık **Wilder yumuşatmalı** RSI: ilk 14 değişimin
  ortalaması, sonra üstel yineleme. `rsi_series()` tam seriyi döndürür.
  StockCharts klasik örneğiyle sabitlendi (RSI(14) ≈ 57.9). Alarm eşikleri
  (`rsi_above`/`rsi_below`) aynı fonksiyonu kullandığı için artık TradingView/
  Yahoo ile tutarlı tetiklenir — davranış değişikliği bilinçli.
- `macd_series()` histogram serisini (line − signal) döndürür; skaler `macd()`
  ile aynı matematik (EMA12/26, signal EMA9), referansla birebir doğrulandı.
- Detay panelinde düz metin `technical_summary` satırı yerine `_tech_strip`:
  tek satırda RSI gauge'ı (0–100, 30/70 aşırı satım/alım bölgeleri `GREEN_DIM`/
  `RED_DIM`, iğne + sayı), MACD mini histogramı (son 16 bar, yeşil/kırmızı,
  sıfır çizgisi, son bar çerçeveli), VWAP sapma oku (▲/▼ + %), ATR değeri.
  Göstergeler 5 dk'lık gün içi spark üzerinde — kısa vadeli momentumdur,
  günlük RSI değildir.
- Testler `tests/test_widget_features.py`'de `IndicatorMathTest`: Wilder referans
  değeri, seri şekli/sınır durumları, macd seri-skaler tutarlılığı.

### RSI/MACD osilatör alt panelleri (2026-12-15)

- Detay panelinde fiyat grafiğinin altına gerçek osilatör panelleri eklendi:
  RSI (0–100 sabit ölçek, 30/70 kesikli seviyeler, sağ eksende güncel değer) ve
  MACD (histogram çubukları + line/signal çizgileri, sıfır çizgisi, simetrik
  ölçek). Paneller fiyat grafiğiyle x-hizalı ve zoom dilimini izler; hesaplama
  ayrıntısı için aşağıdaki 2026-12-15 inceleme düzeltmeleri bölümüne bak.
- `osc_rsi_var`/`osc_macd_var` BooleanVar **varsayılan kapalı** (2026-12-15
  kullanıcı düzeltmesi: indikatörler default açık olmasın); grafik sağ tık
  menüsünden açılabilir. Panel yüksekliği dinamik: açık panel başına 32
  birim `(424/446) + 32*n` — haber rayının WIDTH deseninin HEIGHT hali.
  Etkinleştirince `_apply_news_size` + `reposition` + `render` zinciri
  (`_toggle_osc`) çalışır.
- Osilatör bandı grafiğin altına oturur (RSI 218–244, MACD 250–276); alttaki
  tüm satırlar (divider, pair satırları, range barlar, meta, tech strip,
  korelasyon) ve hover okuma çubuğu `ody` kadar kayar. Yeni dikey ofset
  eklerken grafiğin altındaysa `ody` eklemeyi unutma.
- `macd_lines()` (line, signal, hist) seri üçlüsünü döndürür; `macd_series`
  onun hist kısmıdır. Seriler kapanışın sonuyla sağa hizalanır; grafikte
  x ofseti `n - len(seri)` ile hesaplanır.
- 5 dk'lık intraday veriyle MACD line ilk ~26 bar warmup'tır — panelin sol
  kısmı yatay görünür; bu veri sınırıdır, hata değil.

### Osilatör inceleme düzeltmeleri (2026-12-15, kod review turu)

- **Tam seri üzerinden hesap:** Osilatör panelleri göstergeyi artık zoom/
  downsample öncesi tam kapanış serisinden hesaplar. `_draw_chart` her çizim
  noktasının zoom-öncesi indeksini `src_idx` olarak `_plot`'a yazar (çizgi
  modda `first+i`; mum modunda kovanın son barı `first+b-1`,
  `downsample_ohlc_with_times` ile aynı kova mantığı). `_draw_oscillators`
  tam seriden RSI/MACD hesaplayıp görünen noktaları bu eşlemeyle örnekler —
  zoom seviyesi gösterge değerini değiştirmez, kısa zoomlarda MACD kaybolmaz.
  Seri None içeriyorsa hizalama güvenli olmadığı için paneller çizilmez.
- **MACD ölçek tutarlılığı:** Histogram çubukları 2x güçlendirmeyle çizilir
  ve `peak` hesabı aynı güçlendirmeyi içerir; önceki kod peak'i 2x ile şişirip
  çubuğu 1x çizdiği için histogram yarım ölçekte kalıyordu.
- **Hover çakışması:** Osilatörler açıkken (`ody > 0`) hover okuma çubuğu
  panellerin üzerine biniyordu. Bu durumda eksen-etiket bandı (hover'da zaten
  gizlenen) kompakt tek satırlık okumaya dönüşür: zaman solda, fiyat ortada,
  yüzde sağda. Osilatör kapalıyken özgün 20px bar korunur.
- **Şerit taşma koruması:** `_tech_strip` VWAP/ATR metinlerini çizmeden önce
  `font_pct.measure` ile panel sınırına sığmayı denetler; sığmayan segment
  atlanır (dar 300px panelde ATR taşabiliyordu).
- `widget_features` hijyeni: `rsi_series` docstring'i gerçek uzunlukla
  (`len - period`) uyumlu; `period <= 0` boş seri döner (ZeroDivisionError
  yok); skaler `macd()` artık `macd_lines()`'i çağırır (tek hesap noktası);
  `volume_spike`'ın hiç kullanılmayan `mult` parametresi kaldırıldı — eşik
  kararı çağıranlarda (`stock_widget`, `portfolio_logic`).

### İnceleme tamamlama düzeltmeleri (2026-12-16)

- **Kısa zoom osilatör düzeltmesi:** `_draw_oscillators` içindeki `p["n"] < 20`
  eşiği `p["n"] < 2` yapıldı; böylece 20 barın altına zoomlandığında tam
  seriden hesaplanan RSI/MACD panelleri kaybolmuyor. `src_closes` için
  `math.isfinite` denetimi eklendi.
- **Hover eksen bandı konumu:** Osilatörler açıkken (`ody > 0`) kompakt hover
  okuması gerçek eksen-etiket bandına (`s(210)`, `sy2=202..osc=218`) taşındı ve
  `mono 8 bold` ile sığdırıldı.
- **Yatay seri RSI:** `rsi_series()` içinde `avg_gain == 0 and avg_loss == 0`
  durumu 100.0 (aşırı alım) yerine nötr `50.0` döndürür.
- **i18n:** `i18n.py`'ye `"RSI paneli"` → `"RSI panel"` ve `"MACD paneli"` →
  `"MACD panel"` eklendi.
- **Haber rayı yerleşimi (`detail_news_ui.py`):** `HABERLER` sayacı başlık
  `bbox`'ına göre konumlanıyor (`HABERLER5` çakışması giderildi); her kartın
  `bg`/`accent` yüksekliği ve sonraki `y` ofseti `meta` metninin gerçek
  `bbox`'ından hesaplanıyor (alt satır kırpılması giderildi).
- **Depo hijyeni:** Değişen metin dosyaları LF'ye çekildi; geçici `pip-*`
  klasörleri ve `nul` temizlendi; `docs/ekran-*.png` güncel varsayılan
  görünümle yeniden üretildi.

### Grafik üstü görsel paket (2026-12-16)

- **VWAP eğrisi (1G, varsayılan kapalı):** `widget_features.vwap_series()`
  eklendi (`vwap()` tek kaynak üzerinden onu kullanır). Grafik sağ tık
  menüsündeki **VWAP** anahtarı (`vwap_var=False`) 1G'de tam seriden hesaplanıp
  `src_idx` ile örneklenen kümülatif VWAP çizgisini çizer (çizgi/mum ve log
  ölçek uyumlu).
- **Seans bantları (ABD 1G, varsayılan kapalı):** `widget_features.us_session_spans()`
  `market_time.market_phase` üzerinden erken kapanış dahil PÖ/PS aralıklarını
  çıkarır. **Seans bantları** anahtarı (`session_bands_var=False`) grafik
  arkasına yumuşak PÖ/PS gölgelendirme ekler (`PIL` RGBA şeffaf olduğu için
  çizgi/mum gerisinde kalır).
- **Konum çubuğu tikleri:** `_range_bar(..., ticks=...)` ile `Gün aralığı`
  çubuğunda açılış + önceki kapanış, `52 hafta` çubuğunda portföy maliyet +
  hedef için dikey tik çizilir.
- **Mum modu & aralık dışı pozisyon çizgileri:** Önceki kapanış çizgisi ve tam
  seriden hesaplanan `SMA 20` artık mum modunda da çizilir. `_draw_position_lines`
  grafik aralığı dışındaki `hedef`/`maliyet` seviyelerini sağ kenarda istifli
  `↑`/`↓` oklarla gösterir (`i18n.py` çeviri kuralları eklendi).

### Cyberpunk tema seçenekleri (2026-12-16)

- `stock_widget.py` `PALETTES`/`THEME_LABEL`/`THEME_ORDER` içine dört cyberpunk
  teması eklendi: **Neon** (`neon`, gece moru + neon macenta/camgöbeği/sarı),
  **Siber** (`siber`, derin karbon + elektrik camgöbeği/altın), **Synth**
  (`synth`, outrun mor + gün batımı turuncusu) ve **Blade** (`blade`, siyah +
  turuncu/kehribar). Tüm vurgular beyaz düğme metniyle yüksek kontrastlıdır;
  `i18n.py`'ye `"Neon"`, `"Siber"` (`Cyber`), `"Synth"`, `"Blade"` eklendi.
- `dialogs.py` Ayarlar → Görünüm → Tema seçicisi 2 satıra (üst satır 5 klasik,
  alt satır 4 cyberpunk; `cols=5`) ve her tema için aksan renk örneği noktasına
  (`swatches`) geçirildi; 9 tema tüm DPI ölçeklerinde taşmadan sığar.
- `widget_features.SYMBOL_COLOR_PALETTE` ve `menus.py` `Satır rengi` paleti
  daha canlı, yüksek doygunluklu tonlara güncellendi (`#0095ff`, `#ffbe0b`,
  `#b44cff`, `#00e8c6`, `#ff2a7a`, `#22f06a`).
- **Test veri izolasyonu (`tests/__init__.py`, `tests/test_ui_smoke.py`):**
  `test_ui_smoke.py` `SW_DATA_DIR` / `sw.CONFIG_FILE` yalıtımı olmadan çalıştığı
  için `set_theme()` çağrısı gerçek `%APPDATA%\StockWidget\config.json`
  dosyasına `AAPL/MSFT/NVDA` yazmıştı. `tests/__init__.py` import öncesi geçici
  `SW_DATA_DIR` tanımlar (`atexit` temizli) ve `UiSmokeTest.setUp` her testte
  tüm `sw.*_FILE`/`DATA_DIR` yollarını taze temp dizine yönlendirir.

### Mimari, kalite ve kapsam iyileştirme paketi (2026-12-16)

- **`dialogs.py` parçalandı:** Büyük diyaloglar `dialogs_settings.py` (ayarlar),
  `dialogs_portfolio.py` (portföy editörü) ve `dialogs_alarms.py` (alarm editörü)
  modüllerine ayrıldı; `dialogs.py` ~510 satıra indi ve geriye dönük uyumluluk
  için tüm fonksiyonları yeniden dışa aktarır. `mypy.ini` (31 modül) ve CI
  coverage listesi güncellendi.
- **Tipli `Theme` dataclass (`sw_types.py`, `stock_widget.py`):** `apply_palette`
  artık modül globallerine ek olarak `THEME: Theme` nesnesini günceller;
  `StockWidget.theme` özelliği tipli tema erişimi sağlar.
- **Grafik katmanı kalıcılığı (`config_store.py`, `detail_panel.py`):**
  `chart_log`, `chart_sma`, `chart_vwap`, `chart_session_bands`, `chart_osc_rsi`,
  `chart_osc_macd` ayarları eklendi — tümü varsayılan `False` (proje kuralı
  korunur), kullanıcı açtığında oturumlar arası hatırlanır.
- **`pyproject.toml` & CI coverage eşiği:** `ruff` (`E/F/W/B` bugbear dahil) ve
  `coverage` ayarları `pyproject.toml` altında toplandı; `news.py` yinelenen
  `"CEO"` ve `dialogs.py` kullanılmayan döngü değişkeni temizlendi. CI
  `--fail-under` eşiği `%40`'tan `%65`'e çıkarıldı.
- **Hata yakalama & test kapsamı:** `data_transfer_ui.py`, `detail_panel.py` ve
  `win32_screen.py`'deki geniş `except Exception: pass` blokları daraltıldı.
  `test_ui_smoke.py`'ye `dialogs_cashflow`, `fundamentals_ui`, `Theme` ve grafik
  katmanı kalıcılığı testleri eklendi; `README.md` İngilizce özeti güncellendi.

### `src/` klasör düzeni (2026-12-16)

- Kök dizindeki 32 Python modülünün tamamı `git mv` ile `src/` altına taşındı;
  `AGENT.md` → `docs/agent/AGENT.md` taşındı; `mypy.ini` ayarları
  `pyproject.toml` (`[tool.mypy]`) içine alınarak kaldırıldı.
- `src/stock_widget.py` `_asset_dir()` kaynak modunda `assets/` dizinini kök
  dizinden çözer; `tests/__init__.py`, `tools/{ui_matrix,screenshot,record_demo,bump_version}.py`,
  `packaging/StockWidget*.spec` ve `.github/workflows/{ci,release}.yml` `src/`
  yoluna güncellendi. Kök vitrin ~15 satıra indi.

### Tüm diyaloglar için modern görünüm güncellemesi (2026-12-16)

- **Ortak UI kiti (`src/stock_widget.py`):**
  - `dark_title_bar`: Açık/koyu tema luminans algısı + Windows 11 DWM yuvarlak
    köşe (`33`), tema uyumlu çerçeve (`34`), başlık zemini (`35`) ve metin (`36`).
  - `dialog_header(dlg, title, pad, subtitle=None, badge=None)`: solda `3px`
    dikey `ACCENT` şeridi, isteğe bağlı rozet/alt başlık ve tam genişlik `1px`
    `DIVIDER` çizgisi; `modern_card` eklendi.
  - `modern_button`: koyu temalarda net ayrım için ince `1px` kenarlık + koyu
    yüzeylerde görünür hover aydınlatması.
- **Tüm 10 açılabilir sayfa tek dile alındı:** Ayarlar (tema değişiminde başlık
  çubuğu da anında güncellenir), Portföy, Alarmlar (sessiz saat/ses kartı),
  Nakit ve hareketler, Portföy dağılımı, Korelasyon matrisi, Komut paleti
  (`Ctrl+K` üst accent şeridi + kısayol ipucu), Temel veriler, Takip listesi,
  Sembol grupları, Liste kaydet ve Grafik alarm fiyatı diyalogu.

### Performans ve mimari optimizasyon turu (2026-12-17)

- **`src/ui_kit.py` ayrımı:** Ortak UI kit, Windows 11 DWM başlık çubuğu, renk/animasyon ve Tk yaşam döngüsü yardımcıları `src/stock_widget.py`'den ayrıldı (~410 satır azalma); `stock_widget.py` eski genel API'yi re-export etmeye devam eder ve `apply_palette` içinde `sync_theme(theme)` çağırır.
- **Crosshair & hover çizim optimizasyonu (`src/detail_panel.py`):** Aynı bar indeksinde gereksiz yeniden çizim atlanır, imleç durumu yalnızca değiştiğinde güncellenir; crosshair çizgileri/noktası ve alt okuma çubuğu yeniden yaratılmak yerine `canvas.coords` / `itemconfig` ile yerinde güncellenir.
- **PyInstaller paket budaması (`packaging/StockWidget*.spec`):** Kullanılmayan modüller (`setuptools`, `pkg_resources`, `distutils`, `pip`, `wheel`, `cryptography`, `OpenSSL`, `bcrypt`, `nacl`, `cffi`, `pycparser`, `unittest`, `pydoc`, `doctest`, `xmlrpc`, `pdb`, `lib2to3`, `win32com`) `excludes` listesine alındı ve `optimize=1` açıldı.
- **Günlük ±% hızlı alarm, pasif güncelleme rozeti & opsiyonel makro şerit (2026-12-17):**
  - `set_alarm_level` / `clear_alarm_level` artık `"pct"` türünü de destekler; `detail_panel.py` hızlı alarm penceresine `GÜNLÜK ±% DEĞİŞİM ALARMI` kartı (`±%3` / `±%5` / `±%10` hızlı düğmeler + özel yüzde) eklendi.
  - Yeni GitHub sürümü algılandığında ana kart alt çubuğunda ve Ayarlar başlığında tıklanabilir sessiz `↑ vX.Y.Z` rozeti gösterilir.
  - `macro_strip` (varsayılan `False`): Ayarlar ve sağ tık menüsünden açılabilen tek satırlık `SPY · QQQ · VIX · USD/TRY` makro özet şeridi (`5 dk` TTL, ayrı `_macro_quotes` önbelleği).
- **Portföy dağılımı, takip grafiği, korelasyon ve temel veriler görsel yenilemesi (2026-12-17):**
  - `src/dialogs_allocation.py`: `4x` supersampled PIL donut (`_render_donut_photo`), dilim/satır hover etkileşimi (canlı merkez özeti), çubuk görünümünde üstte yığılmış dağılım şeridi ve `Palet`/`Sembol` renk modu (`alloc_palette`).
  - `src/dialogs_portfolio.py`: Ayarlanabilir portföy takip grafiği (`7G`/`30G`/`90G`/`TÜMÜ`, `Değer`/`Getiri %`, PIL dikey gradient `Dolgu`, opsiyonel `Maliyet` çizgisi varsayılan kapalı, kılavuz çizgileri ve canlı crosshair okuma; tercihler `config.json`'da kalıcı).
  - `src/dialogs_correlation.py`: Yumuşatılmış köşegen (`1.00`), altta `-1..+1` renk ölçeği ve canlı hücre hover yorum çubuğu.
  - `src/fundamentals_ui.py`: Üstte 3 kompakt KPI kartı (`Piyasa Değeri`, `F/K`, `Temettü`), ayırıcılı detay satırları, Beta/Temettü renk vurgusu ve başlıkta `⟳` yenileme düğmesi.
- **Uygulama içi tek tıkla güncelleme (2026-12-19):**
  - `src/updater.py` eklendi: kurulum türünü (`setup`, `onefile`, `scoop`, `source`) algılar, resmi GitHub Release varlığını `SHA256SUMS.txt` ile akışlı indirip sabit zamanlı SHA-256 doğrulamasından geçirir (uyuşmazsa dosyayı siler), `setup` için `/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS`, `onefile` için `.exe.bak` yedekli güvenli değiştirme betiği başlatır.
  - `src/stock_widget.py` `open_update_dialog`: alt çubuk `↑ vX.Y.Z`, Ayarlar rozeti ve manuel güncelleme denetiminden açılan modern ilerleme çubuklu güncelleme penceresi (`İndir ve Güncelle` + `GitHub'da aç`).
- **Denetim & mimari temizlik turu (2026-12-19):**
  - `src/dialogs_palette.py`: Eksik 5 komut (`Makro şerit`, `Mini heatmap`, `Nakit ve hareketler`, `Portföy gizliliği`, `Güncelleme denetle`) ve `THEMES` üzerinden dinamik 9 tema eklendi.
  - `src/portfolio_chart.py`: Portföy geçmişi grafiği `dialogs_portfolio.py`'den ayrıldı (~416 satır azalma) ve `<2` gün geçmiş için bilgi kartı eklendi.
  - `src/dialogs_correlation.py`: `8+`/`12+` sembolde kompakt hücre boyutu eklendi; `src/i18n.py` son 3 çevrilmemiş metin kapatıldı; `tools/update_installed.ps1` isteğe bağlı `-Nuitka` bayrağı kazandı.
- **SEC EDGAR '5 Saniyelik Röntgen' aracı (2026-12-19):**
  - `src/sec_xray.py` + `src/sec_xray_ui.py`: API anahtarsız resmi SEC EDGAR JSON API'si üzerinden ABD hisseleri için nakit/borç, YTD-düzeltmeli aylık nakit yakımı ve runway, 1 yıllık hisse seyreltmesi (`%`), son 180 gün S-3/424B seyreltme başvuruları, son 90 gün Form 4/Rule 144 insider özeti ve tıklanabilir SEC bildirimleri (`24 saat` önbellekli). Detay paneli sağ tık, ana satır sağ tık ve `Ctrl+K` komut paletinden açılır.
- **Modülerleştirme, test bölümü ve SEC Röntgen v2 (2026-12-20):**
  - **Test bölümü:** 4.455 satırlık `tests/test_stock_widget.py` sıfır test kaybıyla `tests/_helpers.py`, `test_quotes.py`, `test_config_store.py`, `test_portfolio_and_alarms.py`, `test_market_and_loop.py`, `test_detail_and_ui.py` ve çekirdek `test_stock_widget.py` (~940 satır) dosyalarına bölündü; `test_api_usage_text` süreç sayaçlarından yalıtıldı.
  - **Monolit sadeleştirme:** `src/stock_widget.py` (4.451 → 3.810 satır) içinden `src/updater_ui.py`, `src/win32_ipc.py` ve `src/market_data.py` ayrıldı (eski genel API re-export'ları korundu); `src/detail_panel.py` (2.563 → 1.861 satır) içinden `src/detail_overlays.py` ve `src/detail_alarm_ui.py` ayrıldı. Yeni ayrılan UI modülleri tipli `sw.THEME` nesnesini kullanır; 2 küçük `mypy` uyarısı (`dialogs_cashflow.py`, `_SERIES_CACHE`) kapatıldı.
  - **SEC Röntgen v2 (`src/sec_xray.py`, `src/sec_xray_ui.py`):** Ek HTTP isteği olmadan son 4 çeyrek nakit/hisse trendi (`cash_history`, `shares_history`), `submissions.recent.items` üzerinden son 90 gün kritik `8-K` sinyalleri (`3.02`, `2.02`, `1.01`, `3.01`, `4.02` vb.), `format_xray_summary()` ile tek tıkla panoya Markdown özet kopyalama ve `i18n.py` EN karşılıkları eklendi.

