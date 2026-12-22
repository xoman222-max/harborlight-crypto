"""Sandbox entrypoint for predicted-crypto-race-01.

Copies the bind-by-receipt file PREDICTED.json from the repository root to
/output/PREDICTED.json. Runs offline, reads no secrets, and writes nothing
else: the live trading bot (bot.py) runs on the entrant's own machine.
"""

import os
import shutil
import sys


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, "PREDICTED.json"),
        os.path.join(os.getcwd(), "PREDICTED.json"),
        "/bot/PREDICTED.json",
    ]
    source = next((p for p in candidates if os.path.isfile(p)), None)
    if source is None:
        print("PREDICTED.json not found next to main.py", file=sys.stderr)
        return 1
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
