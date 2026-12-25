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
            Path(r"C:\Apps\100%Clean\StockWidget.exe"),
            12345,
        )
        self.assertIn("set PID=12345", script)
        self.assertIn(".exe.bak", script)
        self.assertIn("100%%Clean", script)
        self.assertIn('start "" "%DST%"', script)

    def test_nuitka_onefile_compiled_containing_dir_and_pid(self):
        import os
        import sys
        from types import SimpleNamespace
        import win32_ipc

        with tempfile.TemporaryDirectory() as td:
            outer = Path(td) / "StockWidget-1.9.0.exe"
            outer.write_bytes(b"MZ")
            new_bin = Path(td) / "StockWidget-1.9.1.exe"
            new_bin.write_bytes(b"MZ")
            fake_compiled = SimpleNamespace(containing_dir=str(td))
            with (
                mock.patch.object(win32_ipc, "_compiled_info", return_value=fake_compiled),
                mock.patch.object(sys, "argv", [str(outer)]),
                mock.patch.dict(os.environ, {"NUITKA_ONEFILE_PARENT": "4242"}, clear=False),
            ):
                self.assertEqual(updater.detect_install_mode(), "onefile")
                self.assertEqual(updater._real_executable_path(), outer)
                self.assertEqual(updater._real_process_pid(), 4242)
                self.assertTrue(win32_ipc.is_frozen())
                with mock.patch.object(win32_ipc, "_swm", return_value=None):
                    self.assertEqual(win32_ipc.app_launch_command(), f'"{outer}"')
                with mock.patch("updater.subprocess.Popen") as popen_mock:
                    script_path = updater.launch_onefile_replace(new_bin)
                    popen_mock.assert_called_once()
                raw = script_path.read_bytes()
                self.assertNotIn(b"\r\r\n", raw)
                body = raw.decode("utf-8")
                self.assertIn("chcp 65001", body)
                self.assertIn("set PID=4242", body)
                self.assertIn(str(outer), body)

            # Nuitka --standalone (onedir): containing_dir bir üst klasördür ve
            # Nuitka sys.executable'ı sahte "<dist>/python.exe" olarak raporlar;
            # real_executable_path() yine gerçek StockWidget.exe'yi döndürmeli.
            app_dir = Path(td) / "StockWidget"
            app_dir.mkdir()
            standalone_exe = app_dir / "StockWidget.exe"
            standalone_exe.write_bytes(b"MZ")
            (app_dir / "unins000.exe").write_bytes(b"MZ")
            fake_standalone = SimpleNamespace(containing_dir=str(td))
            with (
                mock.patch.object(win32_ipc, "_compiled_info", return_value=fake_standalone),
                mock.patch.object(sys, "executable", str(app_dir / "python.exe")),
                mock.patch.object(sys, "argv", [str(standalone_exe)]),
            ):
                self.assertEqual(win32_ipc.real_executable_path(), str(standalone_exe))
                self.assertEqual(updater.detect_install_mode(), "setup")

    def test_repair_startup_if_stale(self):
        import winreg
        import win32_ipc

        stale_cmd = r'"C:\Users\u\AppData\Local\Temp\onefile_1234\StockWidget.exe"'
        good_cmd = r'"C:\Apps\StockWidget.exe"'

        class _FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with (
            mock.patch.object(win32_ipc, "_swm", return_value=None),
            mock.patch.object(win32_ipc, "is_frozen", return_value=True),
            mock.patch.object(win32_ipc, "app_launch_command", return_value=good_cmd),
            mock.patch.object(winreg, "OpenKey", return_value=_FakeKey()),
            mock.patch.object(winreg, "QueryValueEx", return_value=(stale_cmd, 1)),
            mock.patch.object(win32_ipc, "set_startup", return_value=True) as set_mock,
        ):
            self.assertTrue(win32_ipc.repair_startup_if_stale())
            set_mock.assert_called_once_with(True)

        # Zaten güncel olan kayıt yeniden yazılmaz
        with (
            mock.patch.object(win32_ipc, "_swm", return_value=None),
            mock.patch.object(win32_ipc, "is_frozen", return_value=True),
            mock.patch.object(win32_ipc, "app_launch_command", return_value=good_cmd),
            mock.patch.object(winreg, "OpenKey", return_value=_FakeKey()),
            mock.patch.object(winreg, "QueryValueEx", return_value=(good_cmd, 1)),
            mock.patch.object(win32_ipc, "set_startup", return_value=True) as set_mock,
        ):
            self.assertFalse(win32_ipc.repair_startup_if_stale())
            set_mock.assert_not_called()

    def test_onefile_replace_script_executes_cleanly_on_windows(self):
        import subprocess
        import sys

        if sys.platform != "win32":
            self.skipTest("Windows cmd.exe testi")
        with tempfile.TemporaryDirectory(prefix="sw upd ") as td:
            root = Path(td)
            dst = root / "StockWidget.exe"
            src = root / "StockWidget-1.9.1.exe"
            dst.write_bytes(b"OLD_BINARY_190")
            src.write_bytes(b"NEW_BINARY_191")
            script_path = root / "apply_update.cmd"
            script_text = updater.build_onefile_replace_script(
                src, dst, pid=9999999, launch=False
            )
            script_path.write_bytes(script_text.encode("utf-8"))
            self.assertNotIn(b"\r\r\n", script_path.read_bytes())
            res = subprocess.run(
                ["cmd.exe", "/d", "/c", str(script_path)],
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(dst.read_bytes(), b"NEW_BINARY_191")
            self.assertFalse(src.exists())
            self.assertFalse(dst.with_suffix(".exe.bak").exists())


if __name__ == "__main__":
    unittest.main()
