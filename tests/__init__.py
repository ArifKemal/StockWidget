"""Test paketi izolasyonu: birim/UI testleri asla gerçek %APPDATA%\\StockWidget'a yazmasın."""

import atexit
import os
import shutil
import tempfile

if not os.environ.get("SW_DATA_DIR"):
    _TEST_DATA_DIR = tempfile.mkdtemp(prefix="sw-tests-data-")
    os.environ["SW_DATA_DIR"] = _TEST_DATA_DIR
    atexit.register(shutil.rmtree, _TEST_DATA_DIR, True)
