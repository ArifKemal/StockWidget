<div align="center">

# StockWidget

**Always-on-top Windows desktop stock & portfolio widget.**  
No API key, no account, no subscription. Turkish & English UI.

[![CI](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml/badge.svg)](https://github.com/ArifKemal/StockWidget/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ArifKemal/StockWidget)](https://github.com/ArifKemal/StockWidget/releases/latest)
[![License: MIT](https://img.shields.io/github/license/ArifKemal/StockWidget)](LICENSE)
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

- **Compact always-on-top card:** Live price, daily change, sparkline with volume bars, pre/post-market badges (`PRE`/`POST`), drag-to-reorder rows, and instant cached startup.
- **Rich detail panel:** `1D / 1W / 1M / 1Y` line & candlestick charts, drag-to-zoom, log scale, `SMA 20`, intraday `VWAP` curve, US pre/post session bands, optional Wilder `RSI` & `MACD` oscillator sub-panels, benchmark & symbol comparison, technical strip, range bars with open/prev-close/cost/target ticks, fundamentals, and a collapsible news rail.
- **Portfolio & cashflow:** Cost basis, targets, notes, cash balances, dividends & realized P/L ledger, per-currency totals (no hidden FX guesses), CSV import/export, allocation charts (bar/donut), correlation matrix, privacy hide-amount toggle, and verified JSON backup/restore.
- **Smart alarms:** Price, daily-change, P/L, volume-spike, `RSI`, and `SMA 20` cross alerts with quiet hours, snooze, optional sound, and tray notifications.
- **Multi-market aware:** US (with early-close & extended hours), BIST (Istanbul + holidays), and 24/7 crypto profiles with session-aware refresh pacing.
- **SEC EDGAR 5-Second X-Ray (US stocks):** Keyless, on-demand official SEC EDGAR analysis (24h cached) showing cash/debt, YTD-adjusted monthly burn & runway, 1Y share dilution, 4-quarter cash & share trends, 180-day `S-3`/`424B*` filings, 90-day critical `8-K` & `Form 4`/`Rule 144` signals, clickable `sec.gov` links, and one-click Markdown summary copy.
- **Theme & Layout Studio:** Live-preview custom theme editor (6 seed colors auto-deriving all 20 theme tokens + collapsible 20-token advanced editor, WCAG 2.1 contrast badge, up to 20 saved custom themes with one-click JSON copy/paste sharing) and full card layout customizer (`Classic / Minimal / Trader` presets, per-element row toggles, `240–380 px` card width, `0–18 px` corner radius, pill/square/minimal badges, and system UI/monospace font pickers).
- **Customizable & fast:** 9 built-in themes (including 4 cyberpunk palettes: **Neon**, **Cyber**, **Synth**, **Blade**) + unlimited custom presets, opacity `60–100%`, normal/compact density, large-text accessibility mode, ticker tape mode, heatmap tiles, optional macro strip, multi-monitor edge docking, 4x anti-aliased PIL charts, zero-flicker cached rendering, and one-click SHA-256 verified in-app updates.
- **Polite by design:** One Yahoo Finance chart request per symbol per cycle with automatic keyless Nasdaq fallback (`NQ` badge), exponential backoff, and `429 Retry-After` pacing (~300 requests/day for 5 symbols).

---

## Screenshots

<table>
  <tr>
    <td align="center" width="38%">
      <img src="docs/ekran-ana.png" alt="Main compact stock card"><br>
      <sub>Compact card, sparklines & portfolio summary</sub>
    </td>
    <td align="center" width="62%">
      <img src="docs/ekran-detay.png" alt="Detail chart panel and news rail"><br>
      <sub>Detail panel: chart, position markers, range ticks, tech strip & news rail</sub>
    </td>
  </tr>
</table>

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Alt+S` | Show / hide widget globally |
| `Ctrl+K` | Open command palette (fuzzy actions & symbols) |
| `Ctrl+T` | Toggle scrolling ticker tape mode |
| `Ctrl+F` | Instant symbol / company filter |
| `Esc` | Close detail panel / active overlay |

Right-click the card, any row, or the detail chart for all menus, alarms, overlays, and settings.

---

<details>
<summary><strong>Data sources, rate-limit budget &amp; CSV format</strong></summary>

### Data Sources
- **Primary:** `query1.finance.yahoo.com/v8/finance/chart` — price, day stats, 1D chart, and dividend/split events (`events=div,splits`) in **one request** per symbol per cycle.
- **Extended hours:** `includePrePost=true` with explicit `period1`/`period2` window (no extra request).
- **1W / 1M / 1Y & fundamentals:** Loaded lazily on click and cached (`1W`: 15 min, `1M/1Y`: 60 min, fundamentals: 6 h, news: 30 min).
- **Automatic fallback:** On Yahoo errors (excluding `429`), simple 1–5 letter US symbols fall back to Nasdaq's keyless `/info` + `/chart` endpoints (`NQ` badge; footer indicates real-time vs delayed).
- **Refresh profiles:** Auto (~480 req/day budget scaled to symbol count), Calm (30 m), Normal (15 m), Active (5 m), with API usage stats in **Settings → Data**.

### Portfolio CSV Format
- First five columns: `Sembol;Adet;Ortalama;Hedef;Not` (same format as export).
- Calculated columns and `TOPLAM` rows are ignored; import merges safely and confirms updates to existing positions.

> **Disclaimer:** Quotes may be delayed and extended-hours prices can diverge due to thin liquidity. Not investment advice.

</details>

<details>
<summary><strong>Run from source &amp; development</strong></summary>

```powershell
python -m pip install -r requirements-dev.txt
python src/stock_widget.py
```

Run checks from the repository root:
```powershell
python -m ruff check .
python -m mypy
python -m unittest discover -s tests -t .
python tools/ui_matrix.py
```

</details>

---

## Privacy

StockWidget does **not** collect telemetry, analytics, crash reports, or any personal data, and does **not** transfer user data to any external server. All watchlists, portfolio positions, alarms, notes, and preferences are stored strictly locally in `%APPDATA%\StockWidget\`. Network requests are limited to fetching public market quotes, charts, news, and fundamentals (Yahoo Finance / Nasdaq) and checking for new public GitHub Releases (`api.github.com/repos/ArifKemal/StockWidget/releases/latest`).

## Code Signing

Release artifacts are built reproducibly via [GitHub Actions](.github/workflows/release.yml) with [SLSA build provenance attestations](https://github.com/ArifKemal/StockWidget/attestations) and a CycloneDX SBOM. Free open-source Windows code signing is applied for via [SignPath Foundation](https://signpath.org/) (signing policy: automated `v*` tag releases built from `main`, maintained by `@ArifKemal`). Once approved, official releases will be signed with a certificate provided by SignPath Foundation.

---

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 Arif Kemal.
