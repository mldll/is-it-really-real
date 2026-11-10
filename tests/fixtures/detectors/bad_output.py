"""Test detector plugin that misbehaves on purpose (task M4-05).

Usage: bad_output.py MODE IMAGE, MODE one of `text`, `score-1.5`, `nan`, `two-objects`, `sleep`,
`exit-1`, `no-score`, `bool-score`, `long-label`, `extra-key`, `array`, `big`, `not-utf8`.
Standard library only; never uses the network.
"""

import sys
import time

OUTPUTS = {
    "text": "this picture looks generated\n",
    "score-1.5": '{"score": 1.5}\n',
    "nan": '{"score": NaN}\n',
    "two-objects": '{"score": 0.5}\n{"score": 0.6}\n',
    "no-score": '{"label": "ai"}\n',
    "bool-score": '{"score": true}\n',
    "long-label": '{"score": 0.5, "label": "' + "x" * 41 + '"}\n',
    "extra-key": '{"score": 0.5, "comment": "hi"}\n',
    "array": "[0.5]\n",
}


def main() -> int:
    mode = sys.argv[1]
    if mode == "sleep":
        time.sleep(60)
        return 0
    if mode == "exit-1":
        print('{"score": 0.9}')
        return 1
    if mode == "big":
        sys.stdout.write("x" * (70 * 1024))
        return 0
    if mode == "not-utf8":
        sys.stdout.buffer.write(b'{"score": 0.5, "label": "\xff"}')
        return 0
    sys.stdout.write(OUTPUTS[mode])
    return 0


if __name__ == "__main__":
    sys.exit(main())
