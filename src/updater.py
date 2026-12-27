"""Uygulama içi tek tıkla güncelleme yardımcısı (SHA-256 doğrulamalı).

Yalnızca `https://github.com/ArifKemal/StockWidget/releases/download/v<ver>/`
altındaki resmi çıktıları indirir, `SHA256SUMS.txt` ile bütünlük doğrulaması
yapar ve kurulum türüne göre (Inno Setup veya tek dosya onefile) günceller.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

import requests

import win32_ipc

RELEASE_DOWNLOAD_BASE = "https://github.com/ArifKemal/StockWidget/releases/download"
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024  # 100 MB güvenlik üst sınırı
_VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
_SHA256_LINE_RE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$")


class UpdateError(RuntimeError):
    """İndirme, doğrulama veya uygulama aşamasında oluşan güncelleme hatası."""


def normalize_version(version: str) -> str:
    v = (version or "").strip().lstrip("vV")
    if not _VERSION_RE.fullmatch(v):
        raise UpdateError("Geçersiz sürüm numarası: %r" % (version,))
    return v


def _real_executable_path() -> Path:
    """Nuitka `--onefile` kipinde geçici `%TEMP%` yerine gerçek dış `.exe` yolunu döndürür."""
    return Path(win32_ipc.real_executable_path())


def _real_process_pid() -> int:
    """Nuitka `--onefile` kipinde dış başlatıcı PID'ini, yoksa mevcut PID'i döndürür."""
    raw = (os.environ.get("NUITKA_ONEFILE_PARENT") or "").strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return os.getpid()


def _escape_cmd_val(path: Path) -> str:
    """Windows `.cmd` `set \"K=V\"` satırı için `%` ve `\"` karakterlerini kaçırır."""
    return str(path).replace("%", "%%").replace('"', '""')


def detect_install_mode(
    exe_path: str | Path | None = None,
    frozen: bool | None = None,
) -> str:
    """Çalışan ikiliye göre güncelleme kipini belirler.

    Dönüş değerleri:
      - "source": Python kaynak kodundan çalışıyor (yerinde güncelleme yok)
      - "scoop":  Scoop paketi içinden çalışıyor (`scoop update stockwidget`)
      - "setup":  Inno Setup kurulumu (yanında `unins*.exe` var)
      - "onefile": Tek dosya portatif/yerel `StockWidget.exe`
    """
    is_frozen = bool(
        win32_ipc.is_frozen() or "__compiled__" in globals()
    ) if frozen is None else bool(frozen)
    if not is_frozen:
        return "source"
    path = Path(exe_path) if exe_path is not None else _real_executable_path()
    low = str(path).lower().replace("/", "\\")
    if "\\scoop\\apps\\" in low or "\\scoop\\shims\\" in low:
        return "scoop"
    try:
        parent = path.parent
        if parent.is_dir() and any(parent.glob("unins*.exe")):
            return "setup"
    except OSError:
        pass
    return "onefile"


def release_asset_urls(version: str, mode: str) -> tuple[str, str, str]:
    """(asset_name, asset_url, sums_url) döndürür."""
    ver = normalize_version(version)
    if mode == "setup":
        asset = f"StockWidget-{ver}-setup.exe"
    elif mode == "onefile":
        asset = f"StockWidget-{ver}.exe"
    else:
        raise UpdateError("Bu kurulum türü için otomatik indirme desteklenmiyor: %s" % mode)
    base = f"{RELEASE_DOWNLOAD_BASE}/v{ver}"
    return asset, f"{base}/{asset}", f"{base}/SHA256SUMS.txt"


def parse_sha256sums(text: str) -> dict[str, str]:
    """SHA256SUMS.txt içeriğini `{dosya_adı: küçük_harf_sha256}` sözlüğüne ayrıştırır."""
    out: dict[str, str] = {}
    for line in (text or "").splitlines():
        m = _SHA256_LINE_RE.match(line.strip())
        if not m:
            continue
        digest, name = m.group(1).lower(), os.path.basename(m.group(2).strip())
        if name:
            out[name] = digest
    return out


def verify_file_sha256(path: Path, expected_hex: str) -> bool:
    """Dosyanın SHA-256 özetini sabit zamanlı karşılaştırır."""
    expected = (expected_hex or "").strip().lower()
    if len(expected) != 64:
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return hmac.compare_digest(h.hexdigest().lower(), expected)


def download_verified_release(
    version: str,
    mode: str,
    progress_cb: Callable[[int, int], None] | None = None,
    session: Any = None,
    dest_dir: Path | None = None,
    timeout: int = 30,
) -> Path:
    """Resmi sürüm dosyasını indirir ve SHA256SUMS.txt ile doğrular."""
    ver = normalize_version(version)
    asset_name, asset_url, sums_url = release_asset_urls(ver, mode)
    if not asset_url.startswith(RELEASE_DOWNLOAD_BASE + "/") or not sums_url.startswith(
        RELEASE_DOWNLOAD_BASE + "/"
    ):
        raise UpdateError("Güvensiz indirme adresi reddedildi.")

    http = session if session is not None else requests
    headers = {"User-Agent": f"StockWidget/{ver}"}

    # 1. Önce SHA256SUMS.txt çek — yoksa exe'yi hiç indirme.
    try:
        sums_resp = http.get(sums_url, headers=headers, timeout=timeout)
        sums_resp.raise_for_status()
        sums_map = parse_sha256sums(sums_resp.text)
    except requests.exceptions.RequestException as exc:
        raise UpdateError(f"SHA256SUMS.txt alınamadı: {exc}") from exc

    expected_sha = sums_map.get(asset_name)
    if not expected_sha:
        raise UpdateError(f"SHA256SUMS.txt içinde {asset_name} bulunamadı.")

    # 2. Hedef klasör & akışlı indirme
    target_dir = (
        Path(dest_dir)
        if dest_dir is not None
        else Path(tempfile.gettempdir()) / f"StockWidget-update-{ver}"
    )
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / asset_name
    tmp_path = target_dir / (asset_name + ".part")

    downloaded = 0
    try:
        with http.get(asset_url, headers=headers, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("Content-Length") or 0)
            if total > MAX_DOWNLOAD_BYTES:
                raise UpdateError("İndirme boyutu güvenlik sınırını aşıyor.")
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > MAX_DOWNLOAD_BYTES:
                        raise UpdateError("İndirme boyutu güvenlik sınırını aşıyor.")
                    f.write(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)
    except UpdateError:
        tmp_path.unlink(missing_ok=True)
        raise
    except (requests.exceptions.RequestException, OSError) as exc:
        tmp_path.unlink(missing_ok=True)
        raise UpdateError(f"İndirme başarısız: {exc}") from exc

    # 3. SHA-256 doğrulaması (uyuşmazsa hemen sil)
    if not verify_file_sha256(tmp_path, expected_sha):
        tmp_path.unlink(missing_ok=True)
        raise UpdateError("SHA-256 doğrulaması başarısız; dosya silindi.")

    os.replace(tmp_path, out_path)
    return out_path


def launch_installer_update(setup_exe: Path) -> None:
    """Doğrulanmış Inno Setup paketini sessiz güncelleme bayraklarıyla başlatır."""
    if not setup_exe.is_file():
        raise UpdateError("Kurulum dosyası bulunamadı.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    subprocess.Popen(
        [
            str(setup_exe),
            "/SILENT",
            "/CLOSEAPPLICATIONS",
            "/RESTARTAPPLICATIONS",
        ],
        creationflags=flags,
        close_fds=True,
    )


def build_onefile_replace_script(
    new_exe: Path,
    target_exe: Path,
    pid: int,
    launch: bool = True,
) -> str:
    """Tek dosya exe'yi mevcut süreç kapanınca güvenli değiştiren .cmd içeriği."""
    src = _escape_cmd_val(new_exe)
    dst = _escape_cmd_val(target_exe)
    bak = _escape_cmd_val(target_exe.with_suffix(".exe.bak"))
    launch_line = 'start "" "%DST%"\r\n' if launch else ""
    return (
        "@echo off\r\n"
        "chcp 65001 >NUL\r\n"
        "setlocal\r\n"
        f"set PID={int(pid)}\r\n"
        f'set "SRC={src}"\r\n'
        f'set "DST={dst}"\r\n'
        f'set "BAK={bak}"\r\n'
        "for /L %%i in (1,1,20) do (\r\n"
        '  tasklist /FI "PID eq %PID%" 2>NUL | find /I "%PID%" >NUL\r\n'
        "  if errorlevel 1 goto :replace\r\n"
        "  ping -n 2 127.0.0.1 >NUL\r\n"
        ")\r\n"
        ":replace\r\n"
        'copy /Y "%DST%" "%BAK%" >NUL 2>&1\r\n'
        "for /L %%r in (1,1,15) do (\r\n"
        '  copy /Y "%SRC%" "%DST%" >NUL 2>&1\r\n'
        "  if not errorlevel 1 goto :launch\r\n"
        "  ping -n 2 127.0.0.1 >NUL\r\n"
        ")\r\n"
        'if exist "%BAK%" copy /Y "%BAK%" "%DST%" >NUL 2>&1\r\n'
        "goto :cleanup\r\n"
        ":launch\r\n"
        'del /F /Q "%BAK%" >NUL 2>&1\r\n'
        'del /F /Q "%SRC%" >NUL 2>&1\r\n'
        f"{launch_line}"
        ":cleanup\r\n"
        '(goto) 2>NUL & del "%~f0"\r\n'
    )


def launch_onefile_replace(
    new_exe: Path,
    target_exe: Path | None = None,
    pid: int | None = None,
) -> Path:
    """Doğrulanmış tek dosya exe'yi geçici .cmd ile mevcut exe üzerine uygular."""
    if not new_exe.is_file():
        raise UpdateError("İndirilen güncelleme dosyası bulunamadı.")
    dst = Path(target_exe) if target_exe is not None else _real_executable_path()
    cur_pid = _real_process_pid() if pid is None else int(pid)
    script_path = new_exe.parent / "apply_update.cmd"
    script_text = build_onefile_replace_script(new_exe, dst, cur_pid)
    # write_bytes: Windows'ta write_text'in \r\n -> \r\r\n bozulmasını önler.
    script_path.write_bytes(script_text.encode("utf-8"))
    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    subprocess.Popen(
        ["cmd.exe", "/d", "/c", str(script_path)],
        creationflags=flags,
        close_fds=True,
    )
    return script_path


WHATS_NEW_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "Tema & Düzen Stüdyosu",
        "6 ana renkten 20 token türeten canlı editör, duvar kağıdından palet çıkarma, kart genişliği, rozet ve font seçici.",
    ),
    (
        "Grafik Ölçüm & Treemap",
        "Detay grafiğinde Shift+Sürükle ile iki nokta arası fiyat/% ölçümü ve Portföy Dağılımı'nda Finviz tarzı Treemap.",
    ),
    (
        "Geri Al Şeridi & Kısayol Rehberi",
        "Sembol/alarm silmede hover'da duraklayan 5 sn Geri Al şeridi, ? / F1 kısayol rehberi ve canlı fiyat tick parlaması.",
    ),
    (
        "4x Anti-Aliased Grafikler & SEC Röntgen",
        "Pürüzsüz PIL eğrileri, alarm geçmişi tetikleme ipucu ve ABD hisseleri için 5 saniyelik SEC EDGAR Röntgen.",
    ),
)


def _parse_ver_tuple(raw: str) -> tuple[int, ...] | None:
    v = (raw or "").strip().lstrip("vV")
    if not _VERSION_RE.fullmatch(v):
        return None
    parts = [int(p) for p in v.split(".")]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def should_show_whats_new(last_seen: str | None, current_version: str) -> bool:
    """Yalnızca önceki bir sürümden yükseltildiyse tek seferlik 'Neler yeni?' göster."""
    prev = (last_seen or "").strip()
    cur = (current_version or "").strip()
    if not prev or not cur:
        return False
    prev_v = _parse_ver_tuple(prev)
    cur_v = _parse_ver_tuple(cur)
    if prev_v is None or cur_v is None:
        return prev != cur
    return cur_v > prev_v
