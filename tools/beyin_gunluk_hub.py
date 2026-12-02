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
    daily_root = vault / "daily" / "v3"
    days = sorted(daily_root.rglob("*.md"))
    groups = {}
    for path in days:
        if ".archive" in path.parts:
            continue
        match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", path.stem)
        if not match:
            continue
        year, month, day = (int(part) for part in match.groups())
        if path.parent == daily_root:
            target = "daily/v3/%s" % path.stem
        else:
            folder = path.parent.name
            if not re.fullmatch(r"\d{4}-\d{2}", folder):
                continue
            target = "daily/v3/%s/%s" % (folder, path.stem)
        items = groups.setdefault((year, month), {})
        # During the flat -> daily/v3/YYYY-MM migration both layouts can exist.
        # Prefer the nested generated note so the hub never lists a date twice.
        if day not in items or ("/" in target and "/" not in items[day][0]):
            items[day] = (target, path.stem)
    lines = [START]
    for (year, month), items in sorted(groups.items()):
        label = "%s %d" % (MONTHS[month - 1], year)
        month_key = "%04d-%02d" % (year, month)
        lines.append("## %s" % label)
        lines.append("- Ay notu: [[daily/v3/%s/%s|%s]]" % (month_key, month_key, label))
        for day, (target, _stem) in sorted(items.items()):
            lines.append("- [[%s|%d %s %d]]" % (target, day, MONTHS[month - 1], year))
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
