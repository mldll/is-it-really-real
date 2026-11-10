"""Test detector plugin: prints a fixed score for a PNG (task M4-05).

Usage: fixed_score.py [--score S] [--label L] IMAGE. Exits 1 when IMAGE is not a PNG file, so a
test sees that the plugin received the copy. Standard library only; never uses the network.
"""

import argparse
import json
import sys
from pathlib import Path

PNG = b"\x89PNG\r\n\x1a\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--score", type=float, default=0.87)
    parser.add_argument("--label", default="likely-ai")
    parser.add_argument("image")
    args = parser.parse_args()
    if not Path(args.image).read_bytes().startswith(PNG):
        print("not a PNG", file=sys.stderr)
        return 1
    print("diagnostics go to stderr", file=sys.stderr)
    print(json.dumps({"score": args.score, "label": args.label, "version": "fixed-1.0"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
