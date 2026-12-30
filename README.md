<div align="center">

# StockWidget

**Native Rust, GPU-accelerated always-on-top Windows desktop stock & portfolio widget.**  
No API key, no account, no subscription, no WebView/Electron. Turkish & English UI.

[![CI](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml/badge.svg)](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ArifKemal/StockWidget)](https://github.com/ArifKemal/StockWidget/releases/latest)
[![License: MIT](https://img.shields.io/github/license/ArifKemal/StockWidget)](LICENSE)
![Rust](https://img.shields.io/badge/built%20with-Rust%20%2B%20Direct3D%2011-DE3F24)
![Windows 10/11 64-bit](https://img.shields.io/badge/platform-Windows%2010%2F11%2064--bit-0078D6)

[Download Latest `.exe`](https://github.com/ArifKemal/StockWidget/releases/latest) · [Install with Scoop](#install) · [🇹🇷 Türkçe Dokümantasyon](docs/README.tr.md)

<img src="docs/demo.gif" width="880" alt="StockWidget demo: command palette, detail panel with VWAP & candlestick crosshair, portfolio chart, allocation donut, SEC X-Ray, settings and all 9 themes">

</div>

---

## Install

### Direct Download (Recommended)
Grab **`StockWidget-<version>.exe`** from [Releases](https://github.com/ArifKemal/StockWidget/releases/latest) and double-click — no installation required.

| Package | Best for |
|---|---|
| **`StockWidget-<version>.exe`** | **Recommended.** Single portable file, zero setup. |
| `StockWidget-<version>-setup.exe` | Start Menu shortcut, autostart, and Windows uninstaller. |
| `StockWidget-<version>-portable.zip` | Folder-based portable backup if antivirus flags single-file `.exe`. |

### Package Managers
```powershell
# Scoop (available today)
scoop bucket add stockwidget https://github.com/ArifKemal/StockWidget
scoop install stockwidget
```

> **Winget:** Pending review in `winget-pkgs` — once merged: `winget install ArifKemal.StockWidget`.

<details>
<summary>SmartScreen warning & portable data folder (<code>SW_DATA_DIR</code>)</summary>

- **SmartScreen:** Releases are currently unsigned. If Windows shows *"Windows protected your PC"*, click **More info → Run anyway** (or build from source; signing status: [docs/imzalama.md](docs/imzalama.md)).
- **Settings location:** Stored under `%APPDATA%\StockWidget`. To keep settings next to the `.exe`:
  ```powershell
  $env:SW_DATA_DIR = "$PWD\data"
  .\StockWidget-<version>.exe
  ```

</details>

---

## Highlights

- **Compact always-on-top card:** Live prices with subtle green/red tick flash on updates, sparklines with volume bars, `PRE`/`POST` badges, auto-hiding header **Watchlist & Group quick-tab strip** (`Ctrl+1..9` & `Ctrl+K`), drag-to-reorder rows, hover-pausing 5s **Undo** toast on removal, and instant cached startup.
- **Rich detail panel:** `1D / 1W / 1M / 1Y` 4x anti-aliased line & candlestick charts, drag-to-zoom, **`Shift+Drag` range measurement** (`+$ / % / span`), **draggable chart alarm lines & persistent horizontal price levels/notes** (`Support / Resistance / Entry`), log scale, `SMA 20`, intraday `VWAP`, US pre/post bands, optional `RSI` & `MACD` panels, benchmark comparison, fundamentals, and collapsible news rail.
- **Portfolio & allocation:** Cost basis, targets, notes, cash & dividend/realized P/L ledger, **unified multi-currency FX totals** (`Separate / USD / TRY / EUR`), CSV import/export, **Bar / Donut / clickable Finviz-style Treemap** (`Daily % / P/L %` toggle) allocation views, correlation matrix, privacy mask, and verified JSON backup/restore.
- **Smart alarms & upcoming catalysts:** Price (including live chart-drag adjustment), daily-change, P/L, volume-spike, `RSI`, and `SMA 20` cross alerts with **historical hit-count preview**, quiet hours, snooze, optional sound, and tray notifications — plus an on-demand **Upcoming Catalysts** calendar (`Earnings` & `Ex-Dividend` timeline, 12h cached).
- **SEC EDGAR 5-Second X-Ray (US stocks):** Keyless, on-demand official SEC EDGAR analysis (24h cached) — cash/debt, burn & runway, 1Y dilution, 4-quarter trends, 180d `S-3`/`424B*` & 90d `8-K`/`Form 4` signals, clickable `sec.gov` links, and Markdown summary copy.
- **Theme & Layout Studio:** Live-preview editor with **wallpaper / image palette extraction**, 6 seed colors auto-deriving 20 tokens (+ advanced 20-token editor), WCAG 2.1 contrast badge, up to 20 saved custom themes with JSON copy/paste sharing, and full layout controls (`Classic / Minimal / Trader`, row toggles, `240–380 px` width, corner radius, badges, and system fonts).
- **Fast & keyboard-first:** 9 built-in themes (**Night**, **Slate**, **Graphite**, **Light**, **High Contrast**, **Neon**, **Cyber**, **Synth**, **Blade**) + up to 20 custom themes, `Ctrl+K` command palette, searchable `? / F1` shortcuts guide, ticker tape, mini heatmap, macro strip, multi-monitor docking, one-time *What's New* card, and SHA-256 verified in-app updates.
- **Multi-market & polite:** US (with early-close & extended hours), BIST (Istanbul + holidays), and 24/7 crypto profiles — one Yahoo chart request per symbol per cycle with keyless Nasdaq fallback (`NQ` badge), exponential backoff, and `429 Retry-After` pacing (~300 req/day for 5 symbols).

---

## Screenshots

<table>
  <tr>
    <td align="center" width="38%">
      <img src="docs/ekran-ana.png" alt="Main compact stock card"><br>
      <sub>Compact card, sparklines &amp; portfolio summary</sub>
    </td>
    <td align="center" width="62%">
      <img src="docs/ekran-detay.png" alt="Detail chart panel and news rail"><br>
      <sub>Detail panel: chart, position markers, range ticks, tech strip &amp; news rail</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="44%">
      <img src="docs/ekran-studio.png" alt="Theme and Layout Studio with wallpaper palette extraction"><br>
      <sub>Theme &amp; Layout Studio: live preview, WCAG badge &amp; wallpaper extraction</sub>
    </td>
    <td align="center" width="56%">
      <img src="docs/ekran-treemap.png" alt="Portfolio allocation Finviz-style treemap"><br>
      <sub>Portfolio allocation: Bar, Donut &amp; Finviz-style Treemap</sub>
    </td>
  </tr>
</table>

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Alt+S` | Show / hide widget globally |
| `Ctrl+K` | Open command palette (fuzzy actions, watchlists/groups, catalysts, themes & symbols) |
| `Ctrl+1..9` | Switch Watchlist or Group tab in the quick-tab strip |
| `?` / `F1` | Open grouped & searchable keyboard shortcuts guide |
| `Shift+Drag` | Measure price, `%` change & span on the detail chart |
| `Ctrl+F` | Instant symbol / company filter |
| `Ctrl+H` / `Ctrl+T` | Toggle mini heatmap strip / scrolling ticker tape mode |
| `F5` | Refresh prices immediately |
| `Esc` | Close search, detail panel, or active overlay |

Right-click the card, any row, or the detail chart for all menus, alarms, overlays, and settings.

---

<details>
<summary><strong>Data sources, rate-limit budget &amp; CSV format</strong></summary>

### Data Sources
- **Primary:** `query1.finance.yahoo.com/v8/finance/chart` — price, day stats, 1D chart, and dividend/split events (`events=div,splits`) in **one request** per symbol per cycle.
- **Extended hours:** `includePrePost=true` with explicit `period1`/`period2` window (no extra request).
- **1W / 1M / 1Y, fundamentals & SEC X-Ray:** Loaded lazily on demand and cached (`1W`: 15 min, `1M/1Y`: 60 min, fundamentals: 6 h, news: 30 min, SEC EDGAR `data.sec.gov` / `www.sec.gov`: 24 h).
- **Automatic fallback:** On Yahoo errors (excluding `429`), simple 1–5 letter US symbols fall back to Nasdaq's keyless `/info` + `/chart` endpoints (`NQ` badge; footer indicates real-time vs delayed).
- **Refresh profiles:** Auto (~480 req/day budget scaled to symbol count), Calm (30 m), Normal (15 m), Active (5 m), with API usage stats in **Settings → Data**.

### Portfolio CSV Format
- First five columns: `Sembol;Adet;Ortalama;Hedef;Not` (same format as export).
- Calculated columns and `TOPLAM` rows are ignored; import merges safely and confirms updates to existing positions.

> **Disclaimer:** Quotes may be delayed and extended-hours prices can diverge due to thin liquidity. Not investment advice.

</details>

<details>
<summary><strong>Build from source &amp; development (Rust)</strong></summary>

Requires Windows 10/11 (x64), Rust MSVC toolchain, and CMake.

```powershell
# Run in release mode
cargo run --release -p stock-widget

# Run all workspace tests & Clippy checks
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings

# Build Windows installer (Inno Setup 6)
cargo build --release -p stock-widget
ISCC.exe packaging\installer.iss
```

Workspace architecture:
- `crates/core` — Market data (Yahoo Finance / Nasdaq / FX / RSS), SEC EDGAR X-Ray, portfolio & alarm engine, chart math, theme derivation & wallpaper extraction, i18n
- `crates/win32` — Native Windows integration via [`windows-rs`](https://github.com/microsoft/windows-rs) (DirectComposition/DWM transparency, always-on-top, multi-monitor work area, `Shell_NotifyIconW` tray, `RegisterHotKey`, autostart, single-instance mutex)
- `crates/app` — GPU-accelerated Direct3D 11 UI & interactive canvas charts powered by [`gpui`](https://github.com/zed-industries/gpui)

> Legacy Python v1.x source is archived on the [`archive/python-v1`](https://github.com/ArifKemal/StockWidget/tree/archive/python-v1) branch.

</details>

---

## Privacy

StockWidget does **not** collect telemetry, analytics, crash reports, or any personal data, and does **not** transfer user data to any external server. All watchlists, portfolio positions, alarms, notes, and preferences are stored strictly locally in `%APPDATA%\StockWidget\`. Network requests are limited to fetching public market quotes, charts, news, and fundamentals (Yahoo Finance / Nasdaq), optional on-demand US SEC filings (`data.sec.gov` / `www.sec.gov` when opening SEC X-Ray), and checking for new public GitHub Releases (`api.github.com/repos/ArifKemal/StockWidget/releases/latest`).

## Code Signing

Release artifacts are built reproducibly via [GitHub Actions](.github/workflows/release.yml) with [SLSA build provenance attestations](https://github.com/ArifKemal/StockWidget/attestations) and a CycloneDX SBOM. Free open-source Windows code signing is applied for via [SignPath Foundation](https://signpath.org/) (signing policy: automated `v*` tag releases built from `main`, maintained by `@ArifKemal`). Once approved, official releases will be signed with a certificate provided by SignPath Foundation.

---

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Arif Kemal.
