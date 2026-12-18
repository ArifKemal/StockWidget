"""StockWidget Nuitka derleme betiği (tek derlemede onefile + onedir).

Kullanım (kök dizinden):
    python tools/build_nuitka.py [--version 1.7.0]

Üretilen çıktılar (PyInstaller düzeniyle birebir uyumlu):
    - dist-onefile/StockWidget.exe   (tek dosya ana indirme)
    - dist/StockWidget/              (portatif ZIP ve Inno Setup kaynağı)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXCLUDED_MODULES = (
    "pytest",
    "numpy",
    "matplotlib",
    "pandas",
    "unittest",
    "pydoc",
    "doctest",
    "xmlrpc",
    "pdb",
    "tkinter.test",
    "test",
    "setuptools",
    "pkg_resources",
    "distutils",
    "pip",
    "wheel",
    "cryptography",
    "OpenSSL",
    "bcrypt",
    "nacl",
    "cffi",
    "pycparser",
    "win32com",
)


def _read_app_version() -> str:
    text = (ROOT / "src" / "stock_widget.py").read_text(encoding="utf-8")
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        raise RuntimeError("src/stock_widget.py içinde APP_VERSION bulunamadı")
    return m.group(1)


def _normalize_win_version(version: str) -> str:
    parts = [p for p in re.findall(r"\d+", version)][:4]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts)


def build(version: str, output_dir: Path, keep_build: bool = False) -> tuple[Path, Path]:
    win_ver = _normalize_win_version(version)
    nuitka_out = output_dir
    nuitka_out.mkdir(parents=True, exist_ok=True)

    common = [
        sys.executable,
        "-m",
        "nuitka",
        "--lto=no",
        "--windows-console-mode=disable",
        "--enable-plugin=tk-inter",
        "--include-module=pystray._win32",
        "--include-package-data=tzdata",
        f"--include-data-files={ROOT / 'assets' / 'stock.ico'}=assets/stock.ico",
        f"--windows-icon-from-ico={ROOT / 'assets' / 'stock.ico'}",
        "--company-name=Arif Kemal",
        "--product-name=StockWidget",
        f"--file-version={win_ver}",
        f"--product-version={win_ver}",
        "--file-description=Windows Masaüstü Hisse ve Portföy Widget'ı",
        "--copyright=Copyright (c) 2026 Arif Kemal",
        "--nofollow-import-to=" + ",".join(EXCLUDED_MODULES),
        "--assume-yes-for-downloads",
        "--output-filename=StockWidget.exe",
    ]

    env = os.environ.copy()
    src_path = str(ROOT / "src")
    prev_py = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src_path if not prev_py else f"{src_path}{os.pathsep}{prev_py}"

    t0 = time.monotonic()
    entry = str(ROOT / "src" / "stock_widget.py")

    # 1) Resmi --standalone (onedir) derlemesi: portatif ZIP ve Inno Setup kaynağı.
    # Not: --onefile'ın ara .dist klasörü yalnızca iç paketleme içindir ve exe içermez.
    standalone_out = nuitka_out / "standalone"
    standalone_out.mkdir(parents=True, exist_ok=True)
    print("Nuitka standalone (onedir) derleme başlıyor:", version, flush=True)
    proc_sd = subprocess.run(
        [*common, "--standalone", f"--output-dir={standalone_out}", entry],
        cwd=str(ROOT),
        env=env,
    )
    if proc_sd.returncode != 0:
        raise SystemExit(proc_sd.returncode)

    onedir_src = standalone_out / "stock_widget.dist"
    if not onedir_src.is_dir():
        raise RuntimeError(f"Beklenen standalone klasörü yok: {onedir_src}")

    dist_onedir = ROOT / "dist" / "StockWidget"
    if dist_onedir.exists():
        shutil.rmtree(dist_onedir)
    dist_onedir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(onedir_src, dist_onedir)

    onedir_exe = dist_onedir / "StockWidget.exe"
    if not onedir_exe.is_file():
        found = [p.name for p in dist_onedir.glob("*.exe")]
        raise RuntimeError(f"Beklenen onedir exe yok: {onedir_exe} (mevcut: {found})")

    # 2) Resmi --onefile derlemesi (clcache C nesnelerini yeniden kullanır).
    onefile_out = nuitka_out / "onefile"
    onefile_out.mkdir(parents=True, exist_ok=True)
    print("Nuitka onefile derleme başlıyor:", version, flush=True)
    proc_of = subprocess.run(
        [*common, "--onefile", f"--output-dir={onefile_out}", entry],
        cwd=str(ROOT),
        env=env,
    )
    if proc_of.returncode != 0:
        raise SystemExit(proc_of.returncode)

    onefile_src = onefile_out / "StockWidget.exe"
    if not onefile_src.is_file():
        raise RuntimeError(f"Beklenen onefile çıktısı yok: {onefile_src}")

    dist_onefile = ROOT / "dist-onefile"
    dist_onefile.mkdir(parents=True, exist_ok=True)
    onefile_dst = dist_onefile / "StockWidget.exe"
    shutil.copy2(onefile_src, onefile_dst)

    if not keep_build:
        for extra in (
            onefile_out / "stock_widget.onefile-build",
            onefile_out / "stock_widget.dist",
            onefile_out / "stock_widget.build",
            standalone_out / "stock_widget.build",
        ):
            if extra.exists():
                shutil.rmtree(extra, ignore_errors=True)

    elapsed = time.monotonic() - t0
    size_mb = onefile_dst.stat().st_size / (1024 * 1024)
    print(
        f"Nuitka derleme tamamlandı: {elapsed:.1f}s | onefile={size_mb:.2f} MB | "
        f"onefile={onefile_dst} | onedir={dist_onedir}",
        flush=True,
    )
    return onefile_dst, dist_onedir


def main() -> None:
    parser = argparse.ArgumentParser(description="StockWidget Nuitka derleme betiği")
    parser.add_argument("--version", default="", help="Sürüm numarası (varsayılan: APP_VERSION)")
    parser.add_argument(
        "--output-dir",
        default=str(ROOT / "build" / "nuitka"),
        help="Ara Nuitka derleme klasörü",
    )
    parser.add_argument("--keep-build", action="store_true", help="Ara build klasörlerini silme")
    args = parser.parse_args()
    version = args.version.strip() or _read_app_version()
    build(version=version, output_dir=Path(args.output_dir), keep_build=args.keep_build)


if __name__ == "__main__":
    main()
