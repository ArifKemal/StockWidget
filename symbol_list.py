"""Sembol listesi görünümü ve elle sıralama yardımcıları.

Saf fonksiyonlar: Tk veya yapılandırma dosyasına dokunmaz. `stock_widget.py`
eski API'yi yeniden dışa aktarır.
"""


def filter_symbols(symbols, quotes, query):
    """Sembol ve şirket adında büyük/küçük harf duyarsız arama."""
    query = (query or "").strip().casefold()
    if not query:
        return list(symbols)
    matches = []
    for symbol in symbols:
        name = str((quotes.get(symbol) or {}).get("name") or "")
        if query in symbol.casefold() or query in name.casefold():
            matches.append(symbol)
    return matches


def reorder_symbols(symbols, symbol, before=None):
    """`symbol`ü `before`un konumuna taşır; `before=None` listeyi sonuna ekler."""
    if symbol not in symbols or (before is not None and before not in symbols) or symbol == before:
        return list(symbols), False
    result = list(symbols)
    moving_down = before is None or result.index(symbol) < result.index(before)
    result.remove(symbol)
    if before is None:
        result.append(symbol)
    else:
        target = result.index(before)
        result.insert(target + 1 if moving_down else target, symbol)
    if result == list(symbols):
        return result, False
    return result, True
