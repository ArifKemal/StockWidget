"""Test paketi izolasyonu: `src/` yolunu ekler ve gerçek %APPDATA%\\StockWidget'ı korur."""

import atexit
import os
import shutil
import sys
import tempfile

_SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

if not os.environ.get("SW_DATA_DIR"):
    _TEST_DATA_DIR = tempfile.mkdtemp(prefix="sw-tests-data-")
    os.environ["SW_DATA_DIR"] = _TEST_DATA_DIR
    atexit.register(shutil.rmtree, _TEST_DATA_DIR, True)
