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

    cmd = [
        sys.executable,
        "-m",
        "nuitka",
        "--onefile",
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
        f"--output-dir={nuitka_out}",
        "--output-filename=StockWidget.exe",
        str(ROOT / "src" / "stock_widget.py"),
    ]

    env = os.environ.copy()
    src_path = str(ROOT / "src")
    prev_py = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src_path if not prev_py else f"{src_path}{os.pathsep}{prev_py}"

    t0 = time.monotonic()
    print("Nuitka derleme başlıyor:", version, flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), env=env)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)

    onefile_src = nuitka_out / "StockWidget.exe"
    onedir_src = nuitka_out / "stock_widget.dist"
    if not onefile_src.is_file():
        raise RuntimeError(f"Beklenen onefile çıktısı yok: {onefile_src}")
    if not onedir_src.is_dir():
        raise RuntimeError(f"Beklenen standalone klasörü yok: {onedir_src}")

    dist_onefile = ROOT / "dist-onefile"
    dist_onefile.mkdir(parents=True, exist_ok=True)
    onefile_dst = dist_onefile / "StockWidget.exe"
    shutil.copy2(onefile_src, onefile_dst)

    dist_onedir = ROOT / "dist" / "StockWidget"
    if dist_onedir.exists():
        shutil.rmtree(dist_onedir)
    dist_onedir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(onedir_src, dist_onedir)

    # Nuitka --onefile modunda stock_widget.dist içindeki exe giriş betiği adıyla
    # (stock_widget.exe) üretilebiliyor; portatif ZIP ve Inno Setup StockWidget.exe bekler.
    onedir_exe = dist_onedir / "StockWidget.exe"
    if not onedir_exe.is_file():
        alt_exe = dist_onedir / "stock_widget.exe"
        if alt_exe.is_file():
            alt_exe.rename(onedir_exe)
        else:
            exes = list(dist_onedir.glob("*.exe"))
            if len(exes) == 1:
                exes[0].rename(onedir_exe)
    if not onedir_exe.is_file():
        found = [p.name for p in dist_onedir.glob("*.exe")]
        raise RuntimeError(f"Beklenen onedir exe yok: {onedir_exe} (mevcut: {found})")

    if not keep_build:
        for extra in ("stock_widget.onefile-build",):
            p = nuitka_out / extra
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)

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
