//! Background Tokio workers: quote/macro/FX refresh loop, 30s market-clock tick
//! with sleep-resume wall-clock drift detection, GitHub Releases update checker,
//! and on-demand series/news/correlation loaders.

use std::sync::Arc;
use std::time::{Duration, SystemTime};

use gpui_kit::*;
use serde_json::Value;
use stock_widget_core::config::now_epoch;
use stock_widget_core::CoreEngine;
use tokio::sync::mpsc;

use crate::app::{AppEvent, StockWidgetView};

/// Wall-clock jump threshold (seconds) between 30s ticks that indicates OS sleep/hibernate resume.
const RESUME_DRIFT_SECS: u64 = 90;

impl StockWidgetView {
    pub(crate) fn start_background_workers(&self) {
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            // Immediate initial fetch for quotes, macro strip, FX rates
            Self::run_refresh_cycle(&engine, &tx).await;

            // Periodic quote refresh respecting core refresh_interval_secs
            loop {
                let is_open = engine.is_any_market_active();
                let secs = engine.refresh_interval_secs(is_open).max(60);
                tokio::select! {
                    _ = tokio::time::sleep(Duration::from_secs(secs)) => {}
                    _ = engine.refresh_notify.notified() => {}
                }
                Self::run_refresh_cycle(&engine, &tx).await;
            }
        });

        // 30s market-summary clock/phase tick + OS sleep/resume wall-clock drift detector
        let tx_tick = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let mut interval = tokio::time::interval(Duration::from_secs(30));
            interval.tick().await; // skip immediate
            let mut last_wall = SystemTime::now();
            loop {
                interval.tick().await;
                let now_wall = SystemTime::now();
                let elapsed = now_wall
                    .duration_since(last_wall)
                    .unwrap_or_default()
                    .as_secs();
                last_wall = now_wall;

                if elapsed >= RESUME_DRIFT_SECS {
                    if tx_tick.send(AppEvent::SystemResume).is_err() {
                        break;
                    }
                } else if tx_tick.send(AppEvent::MarketTick).is_err() {
                    break;
                }
            }
        });

        // Background GitHub Releases update checker (3s after startup, then once per 24h)
        let engine_upd = Arc::clone(&self.engine);
        let tx_upd = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            tokio::time::sleep(Duration::from_secs(3)).await;
            loop {
                let enabled = engine_upd
                    .config()
                    .get("auto_check_updates")
                    .and_then(Value::as_bool)
                    .unwrap_or(true);
                if enabled && stock_widget_core::updater::should_auto_check_now(&engine_upd.data_dir)
                {
                    let result = engine_upd.check_for_updates().await;
                    if result.is_ok() {
                        stock_widget_core::updater::record_update_check(&engine_upd.data_dir);
                    }
                    if tx_upd
                        .send(AppEvent::UpdateCheckFinished {
                            manual: false,
                            result,
                        })
                        .is_err()
                    {
                        break;
                    }
                }
                tokio::time::sleep(Duration::from_secs(3600)).await;
            }
        });
    }

    pub(crate) async fn run_refresh_cycle(
        engine: &CoreEngine,
        tx: &mpsc::UnboundedSender<AppEvent>,
    ) {
        match engine.refresh_quotes_with_alarms(false).await {
            Ok((quotes, triggered)) => {
                let _ = tx.send(AppEvent::QuotesRefreshed {
                    quotes,
                    alarms_triggered: triggered.len(),
                    ts: now_epoch(),
                });
            }
            Err(err) => {
                let _ = tx.send(AppEvent::RefreshFailed(err));
            }
        }
        if let Ok(macro_q) = engine.fetch_macro_quotes(false).await {
            let _ = tx.send(AppEvent::MacroRefreshed(macro_q));
        }
        let base = engine
            .config()
            .get("portfolio_base_currency")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string();
        if !base.is_empty() {
            let currencies = vec![
                "USD".to_string(),
                "EUR".to_string(),
                "TRY".to_string(),
                "GBP".to_string(),
            ];
            let rates = engine.fetch_fx_rates(&currencies, &base, false).await;
            let _ = tx.send(AppEvent::FxRefreshed(rates));
        }
    }

    pub fn trigger_refresh(&mut self, force: bool, cx: &mut Context<Self>) {
        if self.refreshing {
            return;
        }
        self.refreshing = true;
        cx.notify();
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            match engine.refresh_quotes_with_alarms(force).await {
                Ok((quotes, triggered)) => {
                    let _ = tx.send(AppEvent::QuotesRefreshed {
                        quotes,
                        alarms_triggered: triggered.len(),
                        ts: now_epoch(),
                    });
                }
                Err(err) => {
                    let _ = tx.send(AppEvent::RefreshFailed(err));
                }
            }
            if let Ok(macro_q) = engine.fetch_macro_quotes(force).await {
                let _ = tx.send(AppEvent::MacroRefreshed(macro_q));
            }
            let base = engine
                .config()
                .get("portfolio_base_currency")
                .and_then(Value::as_str)
                .unwrap_or("")
                .to_string();
            if !base.is_empty() {
                let currencies = vec![
                    "USD".to_string(),
                    "EUR".to_string(),
                    "TRY".to_string(),
                    "GBP".to_string(),
                ];
                let rates = engine.fetch_fx_rates(&currencies, &base, force).await;
                let _ = tx.send(AppEvent::FxRefreshed(rates));
            }
        });
    }

    pub(crate) fn load_series_for(
        &mut self,
        sym: String,
        tf: String,
        force: bool,
        cx: &mut Context<Self>,
    ) {
        if !force
            && (tf == "1G" || tf == "1D")
            && self.quotes.get(&sym).is_some_and(|q| q.spark.len() >= 2)
        {
            self.loading_series = false;
            return;
        }
        let key = format!("{sym}:{tf}");
        if !force && self.series_cache.contains_key(&key) {
            return;
        }
        self.loading_series = true;
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        let extended = self.cfg_bool("extended_hours", true);
        self.tokio_handle.spawn(async move {
            let res = engine
                .fetch_series_with_opts(&sym, &tf, force, extended)
                .await;
            let _ = tx.send(AppEvent::SeriesLoaded {
                symbol: sym,
                tf,
                result: res,
            });
        });
        cx.notify();
    }

    pub fn load_news_for(&mut self, sym: String, force: bool, cx: &mut Context<Self>) {
        if !force && self.news_cache.contains_key(&sym) {
            return;
        }
        self.loading_news = true;
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        let company_only = self.cfg_bool("news_company_only", false);
        self.tokio_handle.spawn(async move {
            let res = engine.fetch_news(&sym, company_only, force).await;
            let _ = tx.send(AppEvent::NewsLoaded {
                symbol: sym,
                result: res,
            });
        });
        cx.notify();
    }

    pub(crate) fn load_correlations_if_needed(&self, _cx: &mut Context<Self>) {
        if self.correlations.is_some() {
            return;
        }
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let corr = engine.compute_correlations(3).await;
            let _ = tx.send(AppEvent::CorrelationsLoaded(corr));
        });
    }

    pub fn trigger_update_check(&mut self, manual: bool, cx: &mut Context<Self>) {
        if self.update_checking || self.update_downloading {
            return;
        }
        self.update_checking = true;
        if manual {
            let en = stock_widget_core::is_en(&self.lang());
            self.update_status = Some((
                false,
                if en {
                    "Checking GitHub Releases…".to_string()
                } else {
                    "GitHub Releases kontrol ediliyor…".to_string()
                },
            ));
        }
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let result = engine.check_for_updates().await;
            let _ = tx.send(AppEvent::UpdateCheckFinished { manual, result });
        });
        cx.notify();
    }

    pub fn trigger_install_update(&mut self, cx: &mut Context<Self>) {
        if self.update_downloading {
            return;
        }
        let Some(info) = self.available_update.clone() else {
            return;
        };
        let en = stock_widget_core::is_en(&self.lang());
        self.update_downloading = true;
        self.update_status = Some((
            false,
            if en {
                format!("Downloading & verifying v{}…", info.version)
            } else {
                format!("v{} indiriliyor ve doğrulanıyor…", info.version)
            },
        ));
        let engine = Arc::clone(&self.engine);
        let tx = self.event_tx.clone();
        self.tokio_handle.spawn(async move {
            let result = engine.download_update(&info).await;
            let _ = tx.send(AppEvent::UpdateDownloadFinished { result });
        });
        cx.notify();
    }
}
