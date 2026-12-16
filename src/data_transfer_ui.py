"""Portföy CSV ve tam yedek aktarım UI akışları.

`stock_widget.py`'den ayrılan kullanıcı dosyası içe/dışa aktarma katmanı. İlk
parametre StockWidget örneğidir; fonksiyonlar ana sınıfa metot olarak bağlanır.
Saf parse/yazma yardımcıları ve path/sürüm sabitleri çağrı anında ana modülden
okunur — böylece test patch noktaları ve frozen path ayrımı korunur.
"""

import csv
import datetime
import json
import logging
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

from i18n import tr as T

log = logging.getLogger("stockwidget")


def _swm() -> Any:
    mod = sys.modules.get("stock_widget")
    if mod is None:
        mod = sys.modules.get("__main__")
    return mod


def import_portfolio_csv(self) -> None:
    """Portföy CSV'sini birleştirme modunda içe aktarır.

    Hesaplanan kolonlar okunmaz; kullanıcı onayı olmadan config değişmez.
    İçe aktarılan semboller izleme listesinde yoksa sona eklenir.
    """
    dlg = getattr(self, "_portfolio_dlg", None)
    parent = dlg if dlg is not None and dlg.winfo_exists() else self.root
    path = filedialog.askopenfilename(
        parent=parent, title=T("Portföyü CSV'den içe aktar"),
        filetypes=[("CSV", "*.csv"), (T("Tüm dosyalar"), "*.*")])
    if not path:
        return
    try:
        with open(path, "rb") as f:
            raw = f.read(_swm().PORTFOLIO_CSV_MAX_BYTES + 1)
    except OSError as exc:
        log.warning("CSV okunamadı: %s", exc)
        messagebox.showwarning("Portföy", "CSV okunamadı:\n%s" % exc,
                               parent=parent)
        return
    if len(raw) > _swm().PORTFOLIO_CSV_MAX_BYTES:
        messagebox.showwarning(
            "Portföy", "CSV çok büyük; en fazla 1 MB destekleniyor.",
            parent=parent)
        return
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1254")
        except UnicodeDecodeError:
            messagebox.showwarning(
                "Portföy", "CSV metni UTF-8 veya Windows-1254 değil.",
                parent=parent)
            return

    parsed = _swm().parse_portfolio_csv_text(text)
    imported = parsed.get("positions") or {}
    errors = list(parsed.get("errors") or [])
    if not imported:
        detail = "\n".join(errors[:8])
        message = "CSV içinde içe aktarılacak geçerli pozisyon yok."
        if detail:
            message += "\n\n" + detail
        messagebox.showwarning("Portföy", message, parent=parent)
        return

    current = _swm().clean_positions(self.cfg.get("positions") or {})
    symbols = list(self.cfg.get("symbols") or [])
    missing = [sym for sym in imported if sym not in symbols]
    room = max(0, _swm().MAX_SYMBOLS - len(symbols))
    add_symbols = missing[:room]
    blocked = set(missing[room:])
    if blocked:
        errors.append(
            "%d sembol %d sembol sınırı nedeniyle alınmayacak: %s" % (
                len(blocked), _swm().MAX_SYMBOLS, ", ".join(sorted(blocked))))
    rows = {sym: rec for sym, rec in imported.items() if sym not in blocked}
    if not rows:
        messagebox.showwarning(
            "Portföy",
            "İçe aktarılacak pozisyonlar sembol sınırına takıldı.",
            parent=parent)
        return

    new_count = sum(1 for sym in rows if sym not in current)
    update_count = len(rows) - new_count
    lines = [
        "CSV içe aktarılsın mı?",
        "",
        "%d pozisyon bulundu: %d yeni, %d güncellenecek." % (
            len(rows), new_count, update_count),
    ]
    if add_symbols:
        lines.append("%d sembol takip listesine eklenecek: %s" % (
            len(add_symbols), ", ".join(add_symbols)))
    if errors:
        lines.extend(["", "Atlanan satırlar:"])
        lines.extend(errors[:7])
        if len(errors) > 7:
            lines.append("… ve %d satır daha" % (len(errors) - 7))
    lines.extend(["", "Mevcut diğer pozisyonlar korunur."])
    if not messagebox.askyesno("Portföy", "\n".join(lines), parent=parent):
        return

    merged = dict(current)
    merged.update(rows)
    self.cfg["positions"] = merged
    if add_symbols:
        self.cfg["symbols"] = symbols + add_symbols
    _swm().save_config(self.cfg)
    log.info("portföy CSV içe aktarıldı: %s (%d pozisyon, %d hata)",
             path, len(rows), len(errors))
    self.build_ui()
    self._restore_position()
    self.refresh_now()
    if dlg is not None and dlg.winfo_exists():
        dlg.destroy()
        self.open_portfolio_editor()
    messagebox.showinfo(
        "Portföy", "CSV içe aktarıldı: %d pozisyon." % len(rows),
        parent=self.root)

def export_portfolio_csv(self) -> None:
    dlg = getattr(self, "_portfolio_dlg", None)
    parent = dlg if dlg is not None and dlg.winfo_exists() else self.root
    path = filedialog.asksaveasfilename(
        parent=parent, title="Portföyü CSV'ye aktar",
        defaultextension=".csv",
        initialfile="portfoy-%s.csv" % datetime.date.today().strftime(
            "%Y%m%d"),
        filetypes=[("CSV", "*.csv"), ("Tüm dosyalar", "*.*")])
    if not path:
        return
    rows = _swm().portfolio_csv_rows(self.cfg.get("positions") or {}, self.last)
    try:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(_swm().PORTFOLIO_CSV_HEADER)
            writer.writerows(rows)
            totals = self._portfolio_by_currency()
            if totals:
                writer.writerow([])
                writer.writerow(["TOPLAM", "", "", "", "", "", "",
                                 "Deger", "Maliyet", "KarZarar",
                                 "GunlukDegisim"])
                for ccode, bucket in sorted(totals.items()):
                    writer.writerow(["", "", "", "", "", ccode, "",
                                     round(bucket["value"], 4),
                                     round(bucket["cost"], 4),
                                     round(bucket["value"]
                                           - bucket["cost"], 4),
                                     round(bucket["day"], 4)])
    except OSError as exc:
        log.warning("CSV yazılamadı: %s", exc)
        messagebox.showwarning("Portföy", "CSV yazılamadı:\n%s" % exc,
                               parent=parent)
        return
    log.info("portföy CSV: %s (%d satır)", path, len(rows))
    messagebox.showinfo("Portföy", "CSV kaydedildi:\n%s" % path,
                        parent=parent)

def export_backup(self) -> None:
    """Tam kullanıcı verisini şema versiyonlu JSON yedeğine yazar."""
    dlg = getattr(self, "_settings_dlg", None)
    parent = dlg if dlg is not None and dlg.winfo_exists() else self.root
    path = filedialog.asksaveasfilename(
        parent=parent, title=T("StockWidget yedeği oluştur"),
        defaultextension=".json",
        initialfile="stockwidget-yedek-%s.json"
                    % datetime.date.today().strftime("%Y%m%d"),
        filetypes=[("JSON", "*.json"), (T("Tüm dosyalar"), "*.*")])
    if not path:
        return
    payload = _swm().build_backup_payload(
        self.cfg, getattr(self, "history", []),
        getattr(self, "alarm_history", []),
        getattr(self, "_api_stats", None), _swm().APP_VERSION)
    if not _swm()._atomic_write_json(path, payload, indent=2):
        messagebox.showwarning(
            "Yedek", "Yedek yazılamadı.", parent=parent)
        return
    log.info("yedek oluşturuldu: %s", path)
    messagebox.showinfo(
        "Yedek", "Yedek kaydedildi:\n%s" % path, parent=parent)

def restore_backup(self) -> None:
    """Yedeği doğrular, güvenlik kopyası alır ve kullanıcı verisini yükler."""
    dlg = getattr(self, "_settings_dlg", None)
    parent = dlg if dlg is not None and dlg.winfo_exists() else self.root
    path = filedialog.askopenfilename(
        parent=parent, title=T("StockWidget yedeğini geri yükle"),
        filetypes=[("JSON", "*.json"), (T("Tüm dosyalar"), "*.*")])
    if not path:
        return
    try:
        if os.path.getsize(path) > 5_000_000:
            raise ValueError("yedek dosyası çok büyük")
        with open(path, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    except (OSError, ValueError, RecursionError) as exc:
        messagebox.showwarning(
            "Yedek", "Yedek okunamadı:\n%s" % exc, parent=parent)
        return
    parsed, error = _swm().parse_backup_payload(raw, _swm().PALETTES)
    if parsed is None:
        messagebox.showwarning("Yedek", error or "Yedek geçersiz.",
                               parent=parent)
        return

    cfg = parsed["config"]
    positions = cfg.get("positions") or {}
    alarms = cfg.get("alarms") or {}
    lines = [
        "Yedek geri yüklensin mi?",
        "",
        "%d sembol, %d pozisyon, %d alarm yüklenecek." % (
            len(cfg.get("symbols") or []), len(positions), len(alarms)),
        "Mevcut ayarlar, portföy ve alarmlar değişir.",
        "Geri yüklemeden önce mevcut durumun güvenlik kopyası alınır.",
    ]
    if parsed.get("created_at"):
        lines.append("Yedek tarihi: " + parsed["created_at"])
    if not messagebox.askyesno("Yedek", "\n".join(lines), parent=parent):
        return

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safety = os.path.join(
        _swm().DATA_DIR, "backup-before-restore-%s.json" % stamp)
    current = _swm().build_backup_payload(
        self.cfg, getattr(self, "history", []),
        getattr(self, "alarm_history", []),
        getattr(self, "_api_stats", None), _swm().APP_VERSION)
    if not _swm()._atomic_write_json(safety, current, indent=2):
        messagebox.showwarning(
            "Yedek", "Güvenlik kopyası yazılamadı; geri yükleme durdu.",
            parent=parent)
        return

    ok_config = _swm().write_config_file(_swm().CONFIG_FILE, cfg)
    if not ok_config:
        messagebox.showwarning(
            "Yedek", "Config yazılamadı; geri yükleme tamamlanamadı.",
            parent=parent)
        return
    ok_history = _swm().save_history_file(_swm().HISTORY_FILE, parsed["history"])
    ok_alarms = _swm().save_alarm_history_file(
        _swm().ALARM_HISTORY_FILE, parsed["alarm_history"])
    ok_stats = True
    if parsed.get("api_stats") is not None:
        ok_stats = _swm().save_api_stats_file(_swm().API_STATS_FILE, parsed["api_stats"])

    self.cfg = cfg
    self.history = parsed["history"]
    self.alarm_history = parsed["alarm_history"]
    self._api_stats = parsed.get("api_stats")
    if hasattr(self, "_alarm_state"):
        self._alarm_state.clear()
    if hasattr(self, "_alarm_msg"):
        self._alarm_msg = ""
    # Veri sahipliği değişen diyaloglar eski config ile açık kalmasın.
    detail = getattr(self, "_detail", None)
    if detail is not None:
        try:
            detail.close(animate=False)
        except tk.TclError:
            pass
    for attr in ("_editor", "_portfolio_dlg", "_cashflow_dlg", "_alarms_dlg",
                 "_alloc_dlg", "_corr_dlg", "_groups_dlg", "_palette_dlg"):
        child = getattr(self, attr, None)
        if child is None:
            continue
        try:
            child.destroy()
        except tk.TclError:
            pass
        setattr(self, attr, None)
    self.build_ui()
    self._restore_position()
    self.refresh_now()
    self._refresh_settings()
    log.info("yedek geri yüklendi: %s", path)
    if ok_history and ok_alarms and ok_stats:
        messagebox.showinfo(
            "Yedek", "Yedek geri yüklendi.\nGüvenlik kopyası:\n%s" % safety,
            parent=self.root)
    else:
        messagebox.showwarning(
            "Yedek", "Config yüklendi; bazı tarihçe dosyaları yazılamadı.",
            parent=self.root)
