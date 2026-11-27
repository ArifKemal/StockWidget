"""Günlük hub'ını (knowledge/gunlukler.md) daily/v3 notlarından üretir.

Kullanım:
  python tools/beyin_gunluk_hub.py            # yazar (marker bloğu)
  python tools/beyin_gunluk_hub.py --check    # yalnız karşılaştırır

Vault yolu: --vault, BEYIN_VAULT veya %USERPROFILE%\\Documents\\Beynim.
Yazma, `beyin.py note-edit` üzerinden yapılır (Beyin kilit/hash kuralları).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
          "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
START = "<!-- gunlukler:start -->"
END = "<!-- gunlukler:end -->"
HUB = "knowledge/gunlukler.md"


def build_block(vault: Path) -> str:
    days = sorted((vault / "daily" / "v3").glob("*.md"))
    groups = {}
    for path in days:
        match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", path.stem)
        if not match:
            continue
        year, month, day = (int(part) for part in match.groups())
        groups.setdefault((year, month), []).append((day, path.stem))
    lines = [START]
    for (year, month), items in sorted(groups.items()):
        lines.append("## %s %d" % (MONTHS[month - 1], year))
        for day, stem in sorted(items):
            lines.append("- [[daily/v3/%s|%d %s %d]]" % (stem, day, MONTHS[month - 1], year))
    lines.append(END)
    return "\n".join(lines)


def read_hub(vault: Path) -> tuple[str, str]:
    path = vault / HUB
    text = path.read_text(encoding="utf-8")
    if START not in text or END not in text:
        raise SystemExit("hub marker yok: %s" % HUB)
    return path, text


def current_block(text: str) -> str:
    start = text.index(START)
    end = text.index(END) + len(END)
    return text[start:end]


def run_beyin(vault: Path, args: list[str], payload: dict | None = None) -> dict:
    cli = vault / "beyin.py"
    command = [sys.executable, str(cli), "--vault", str(vault)] + args
    if payload is None:
        proc = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    else:
        handle, name = tempfile.mkstemp(suffix=".json", text=True)
        os.close(handle)
        Path(name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        try:
            proc = subprocess.run(command + ["--file", name], capture_output=True,
                                  text=True, encoding="utf-8")
        finally:
            Path(name).unlink(missing_ok=True)
    if proc.returncode != 0:
        raise SystemExit("beyin.py hatası: %s %s" % (proc.stdout.strip(), proc.stderr.strip()))
    return json.loads(proc.stdout or "{}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--vault", default=os.environ.get("BEYIN_VAULT",
                        str(Path.home() / "Documents" / "Beynim")))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    vault = Path(args.vault).expanduser()
    _, text = read_hub(vault)
    old = current_block(text)
    new = build_block(vault)
    if old == new:
        print("hub güncel")
        return 0
    if args.check:
        print("hub eski; fark var")
        print(new)
        return 1
    sha = run_beyin(vault, ["note-read", HUB, "--json"])["sha256"]
    result = run_beyin(vault, ["note-edit"], {
        "source": HUB,
        "expected_sha256": sha,
        "edits": [{"old": old, "new": new}],
    })
    print("hub yazıldı:", result.get("sha256", "")[:12])
    return 0


if __name__ == "__main__":
    sys.exit(main())
