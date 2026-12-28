"""One version of browser-use and one of browser-use-sdk across the docs.

Change the constant, run with --write, then regenerate llms.txt. CI runs the offline check, and --live compares with PyPI and npm daily.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
BROWSER_USE = "1.0.12"
BROWSER_USE_SDK = "3.15.0"

# name, wanted version, pattern whose second group is what follows the name. "<version>", "@latest" and a 0.x range (",<1") are not pins.
PINS = (
    ("browser-use", f"=={BROWSER_USE}", re.compile(r"(?<![\w/-])(browser-use(?:\[[\w,]+\])?)((?:==|>=|~=|@[\^~]?)\d[\w.]*\w)(?![\w.]*,<1)")),
    ("browser-use-sdk", BROWSER_USE_SDK, re.compile(r"(?<![\w/-])(browser-use-sdk(?:\[[\w,]+\])?(?:==|@))([\^~]?\d[\w.]*\w)")),
)
# An install or run command that names browser-use without a version.
UNPINNED = re.compile(r"(?:pip install|uv add|uv tool install|--from) ['\"]?browser-use(?:\[[\w,]+\])?(?![\w=\[@>~<-])")


def pages() -> list[Path]:
    """Every page we write. The 0.x archive keeps its own versions, and the llms files are generated."""
    docs = ROOT / "docs"
    return [p for p in sorted(docs.rglob("*.md*")) if p.relative_to(docs).parts[:2] != ("open-source", "legacy")]


def check(write: bool = False) -> list[str]:
    errors = []
    for path in pages():
        text = path.read_text()
        for name, wanted, pattern in PINS:
            found = {m[2] for m in pattern.finditer(text)} - {wanted}
            if found and write:
                text = pattern.sub(rf"\g<1>{wanted}", text)
                path.write_text(text)
            elif found:
                errors.append(f"{path.relative_to(ROOT)} pins {name} {', '.join(sorted(found))}, not {wanted}")
        errors += [f"{path.relative_to(ROOT)} has no version in: {m[0]}" for m in UNPINNED.finditer(text)]
    return errors


def fetch(url: str) -> dict:
    with urlopen(url, timeout=30) as response:
        return json.load(response)


def live() -> list[str]:
    published = [
        ("browser-use on PyPI", BROWSER_USE, fetch("https://pypi.org/pypi/browser-use/json")["info"]["version"]),
        ("browser-use-sdk on PyPI", BROWSER_USE_SDK, fetch("https://pypi.org/pypi/browser-use-sdk/json")["info"]["version"]),
        ("browser-use-sdk on npm", BROWSER_USE_SDK, fetch("https://registry.npmjs.org/browser-use-sdk/latest")["version"]),
    ]
    return [f"{name} is {now}, the docs say {ours}" for name, ours, now in published if now != ours]


def main() -> int:
    errors = check(write="--write" in sys.argv)
    if "--live" in sys.argv:
        errors += live()
    for error in errors:
        print("Error", error)
    print(f"browser-use {BROWSER_USE}, browser-use-sdk {BROWSER_USE_SDK}: {len(errors)} errors")
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
