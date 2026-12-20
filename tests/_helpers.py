"""StockWidget testleri için paylaşılan sahte nesneler ve yardımcılar."""
import stock_widget as sw


class _StubFont:
    """tkfont.Font yerine ölçüm yapan basit sahte font."""

    def measure(self, text):
        return len(text) * 10



class _FakeCanvas:
    """Tk tuvali yerine çizilen öğelerin etiketlerini kaydeder."""

    def __init__(self):
        self.items = []
        self._id = 0
        self.bindings = {}

    def _add(self, kind, tags, opts=None):
        self._id += 1
        self.items.append({"id": self._id, "kind": kind,
                           "tags": tuple(tags or ()), "opts": dict(opts or {})})
        return self._id

    def delete(self, tag):
        self.items = [it for it in self.items
                      if it["id"] != tag and tag not in it["tags"]]

    def itemconfig(self, item, **kwargs):
        for it in self.items:
            if it["id"] == item:
                it["opts"].update(kwargs)
                return

    def tag_bind(self, tag, event, callback):
        self.bindings[(tag, event)] = callback

    def bbox(self, item):
        for it in self.items:
            if it["id"] == item:
                text = str(it["opts"].get("text") or "")
                lines = max(1, len(text) // 38 + 1)
                return (0, 0, 100, lines * 14)
        return None

    def create_text(self, *args, **kwargs):
        return self._add("text", kwargs.get("tags"), kwargs)

    def create_rectangle(self, *args, **kwargs):
        return self._add("rect", kwargs.get("tags"), kwargs)

    def create_arc(self, *args, **kwargs):
        return self._add("arc", kwargs.get("tags"), kwargs)

    def create_line(self, *args, **kwargs):
        return self._add("line", kwargs.get("tags"), kwargs)

    def create_oval(self, *args, **kwargs):
        return self._add("oval", kwargs.get("tags"), kwargs)

    def create_image(self, *args, **kwargs):
        return self._add("image", kwargs.get("tags"), kwargs)

    def coords(self, item, *xy):
        for it in self.items:
            if it["id"] == item:
                if xy:
                    it["pos"] = xy
                return ()
        return ()

    def tag_raise(self, tag, above=None):
        return None

    def create_polygon(self, *args, **kwargs):
        return self._add("polygon", kwargs.get("tags"), kwargs)



class _Resp:
    def __init__(self, payload=None, status=200, headers=None):
        self._payload = payload
        self.status_code = status
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise sw.requests.exceptions.HTTPError(
                "HTTP %s" % self.status_code, response=self)

    def json(self):
        return self._payload



def _chart_payload(closes, stamps, price=1.0, prev=1.0):
    return {"chart": {"result": [{
        "meta": {"regularMarketPrice": price, "chartPreviousClose": prev,
                 "currency": "USD", "shortName": "Test"},
        "timestamp": stamps,
        "indicators": {"quote": [{
            "close": closes, "open": list(closes),
            "high": list(closes), "low": list(closes),
            "volume": [1] * len(closes),
        }]},
    }]}}

