#!/usr/bin/env python3
"""Write docs/game/captcha-run.json, the game behind the cursor on the start page, from scripts/captcha-run.js.

Mintlify loads every .js file in docs/ on every page. A JSON file is only served, so layout.js can fetch it when it is needed.
Run python3 scripts/build_game.py after a change, or add --check in CI.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "game" / "captcha-run.json"

built = json.dumps((ROOT / "scripts" / "captcha-run.js").read_text(encoding="utf-8"), ensure_ascii=False) + "\n"
if "--check" in sys.argv:
    if not OUT.exists() or OUT.read_text(encoding="utf-8") != built:
        sys.exit("docs/game/captcha-run.json is stale. Run: python3 scripts/build_game.py")
else:
    OUT.write_text(built, encoding="utf-8")
