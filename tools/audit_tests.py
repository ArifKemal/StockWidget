"""Run the unittest suite with workspace-safe temporary directories.

The scheduled (sandboxed) audit session cannot always re-enter directories
created by ``tempfile.mkdtemp`` on Windows: the 0700 ACL is not inherited from
the workspace.  This runner patches ``mkdtemp`` for the duration of the audit
so temporary directories are created with ``os.makedirs`` under
``.audit-tmp``, where the workspace ACL applies.

Normal development should keep using ``python -m unittest``.
"""
import os
import shutil
import sys
import tempfile
import unittest
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, ".audit-tmp")


def _workspace_mkdtemp(suffix=None, prefix=None, dir=None):
    base = dir or BASE
    os.makedirs(base, exist_ok=True)
    name = "%s%s%s" % (prefix or "tmp", uuid.uuid4().hex, suffix or "")
    path = os.path.join(base, name)
    os.makedirs(path)
    return path


def main():
    original = tempfile.mkdtemp
    tempfile.mkdtemp = _workspace_mkdtemp
    result = None
    try:
        suite = unittest.defaultTestLoader.discover(
            os.path.join(ROOT, "tests"), pattern="test_*.py",
            top_level_dir=ROOT)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        tempfile.mkdtemp = original
        if result is not None and result.wasSuccessful():
            shutil.rmtree(BASE, ignore_errors=True)
    return 0 if result is not None and result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
