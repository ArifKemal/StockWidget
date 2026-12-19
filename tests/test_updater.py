"""Uygulama içi SHA-256 doğrulamalı güncelleyici (src/updater.py) birim testleri."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import updater


class _FakeResponse:
    def __init__(self, content: bytes = b"", text: str = "", status_code: int = 200):
        self._content = content
        self.text = text
        self.status_code = status_code
        self.headers = {"Content-Length": str(len(content))}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise updater.requests.exceptions.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, chunk_size: int = 65536):
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i : i + chunk_size]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class UpdaterTest(unittest.TestCase):
    def test_normalize_version_and_urls(self):
        self.assertEqual(updater.normalize_version("v1.8.0"), "1.8.0")
        self.assertEqual(updater.normalize_version("1.9.2.0"), "1.9.2.0")
        with self.assertRaises(updater.UpdateError):
            updater.normalize_version("../1.8.0")
        with self.assertRaises(updater.UpdateError):
            updater.normalize_version("1.8.0-beta")

        name, url, sums = updater.release_asset_urls("1.8.0", "setup")
        self.assertEqual(name, "StockWidget-1.8.0-setup.exe")
        self.assertTrue(url.endswith("/v1.8.0/StockWidget-1.8.0-setup.exe"))
        self.assertTrue(sums.endswith("/v1.8.0/SHA256SUMS.txt"))

        name2, url2, _ = updater.release_asset_urls("1.8.0", "onefile")
        self.assertEqual(name2, "StockWidget-1.8.0.exe")
        self.assertTrue(url2.endswith("/v1.8.0/StockWidget-1.8.0.exe"))

    def test_detect_install_mode(self):
        self.assertEqual(updater.detect_install_mode(frozen=False), "source")
        self.assertEqual(
            updater.detect_install_mode(
                r"C:\Users\u\scoop\apps\stockwidget\current\StockWidget.exe",
                frozen=True,
            ),
            "scoop",
        )
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            exe = p / "StockWidget.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(updater.detect_install_mode(exe, frozen=True), "onefile")
            (p / "unins000.exe").write_bytes(b"MZ")
            self.assertEqual(updater.detect_install_mode(exe, frozen=True), "setup")

    def test_parse_sha256sums_and_verify(self):
        payload = b"stockwidget-test-binary"
        digest = hashlib.sha256(payload).hexdigest()
        parsed = updater.parse_sha256sums(
            f"{digest}  StockWidget-1.8.0.exe\n"
            f"invalid line\n"
            f"{digest.upper()} *StockWidget-1.8.0-setup.exe\n"
        )
        self.assertEqual(parsed["StockWidget-1.8.0.exe"], digest)
        self.assertEqual(parsed["StockWidget-1.8.0-setup.exe"], digest)
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "bin.exe"
            fp.write_bytes(payload)
            self.assertTrue(updater.verify_file_sha256(fp, digest))
            self.assertFalse(updater.verify_file_sha256(fp, "0" * 64))

    def test_download_verified_release_success_and_mismatch(self):
        payload = b"MZ" + b"\x00" * 1024
        good_sha = hashlib.sha256(payload).hexdigest()
        bad_sha = "f" * 64
        progress_hits: list[tuple[int, int]] = []

        def fake_get_good(url: str, **_kw):
            if url.endswith("SHA256SUMS.txt"):
                return _FakeResponse(text=f"{good_sha}  StockWidget-1.9.0.exe\n")
            return _FakeResponse(content=payload)

        fake_session = mock.Mock()
        fake_session.get.side_effect = fake_get_good

        with tempfile.TemporaryDirectory() as td:
            out = updater.download_verified_release(
                "1.9.0",
                "onefile",
                progress_cb=lambda d, t: progress_hits.append((d, t)),
                session=fake_session,
                dest_dir=Path(td),
            )
            self.assertTrue(out.is_file())
            self.assertEqual(out.read_bytes(), payload)
            self.assertTrue(progress_hits)

        def fake_get_bad(url: str, **_kw):
            if url.endswith("SHA256SUMS.txt"):
                return _FakeResponse(text=f"{bad_sha}  StockWidget-1.9.0.exe\n")
            return _FakeResponse(content=payload)

        fake_session.get.side_effect = fake_get_bad
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(updater.UpdateError):
                updater.download_verified_release(
                    "1.9.0", "onefile", session=fake_session, dest_dir=Path(td)
                )
            # Bozuk dosya kesinlikle diskte bırakılmaz
            self.assertEqual(list(Path(td).iterdir()), [])

    def test_build_onefile_replace_script(self):
        script = updater.build_onefile_replace_script(
            Path(r"C:\Temp\StockWidget-1.9.0.exe"),
            Path(r"C:\Apps\StockWidget.exe"),
            12345,
        )
        self.assertIn("set PID=12345", script)
        self.assertIn(".exe.bak", script)
        self.assertIn('start "" "%DST%"', script)


if __name__ == "__main__":
    unittest.main()
