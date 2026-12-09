"""Paylaşılan veri şekilleri (TypedDict); Tk ve ağ yok.

Quote anahtarları `quotes.fetch_quote` çıktısıyla birebir aynıdır. Nasdaq
yedekleri ve snapshot'tan dönen kayıtlar eksik alanlar içerebildiği için
tüm anahtarlar isteğe bağlıdır (total=False).
"""
from typing import Any, TypedDict


class QuoteDict(TypedDict, total=False):
    symbol: str
    name: str
    currency: str
    exchange: str
    exchange_code: str
    market_state: str
    timezone: str
    instrument_type: str
    quote_ts: float | None
    bar_ts: float | None
    price: float
    prev_close: float
    change_pct: float
    change_abs: float
    ext_session: str | None
    ext_price: float | None
    ext_change_pct: float | None
    ext_change_abs: float | None
    open: float | None
    day_high: float | None
    day_low: float | None
    high_52w: float | None
    low_52w: float | None
    volume: float | None
    spark: list[float]
    spark_times: list[float]
    spark_volumes: list[float]
    spark_ohlc: list[tuple[float, float, float, float]]
    dividends: list[Any]
    splits: list[Any]
    source: str
    source_label: str
    delayed: bool


class PositionDict(TypedDict, total=False):
    qty: float
    avg: float
    target: float
    note: str


class AlarmDict(TypedDict, total=False):
    above: float
    below: float
    pct: float
    profit: float
    loss: float
    extended: bool
