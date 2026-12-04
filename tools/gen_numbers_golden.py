#!/usr/bin/env python3
"""Write golden/numbers.jsonl: num-to-text's readings, the spec for Retype's Numbers.

Each line is {"lang", "financial", "input", "expected"} where expected is the
string num-to-text's converter.number_to_text returns, or null when it refuses.
Needs num2words (num-to-text's dependency); run it from a venv that has it:

    <venv>/bin/python tools/gen_numbers_golden.py [path/to/num-to-text]

The inputs are fixed (seeded), so a re-run only changes the file when the
converter or num2words changes.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NUM_TO_TEXT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent.parent / "num-to-text"
OUT = HERE.parent / "golden" / "numbers.jsonl"

sys.path.insert(0, str(NUM_TO_TEXT))
from converter import number_to_text  # noqa: E402
from languages import _LANG_MAP  # noqa: E402


def inputs() -> list[str]:
    """Every case once, in a stable order."""
    rng = random.Random(20261203)
    values: list[str] = [str(n) for n in range(0, 1101)]
    for k in range(3, 19):                      # 10^k and its neighbours, to 18 digits
        p = 10 ** k
        values += [str(p - 1), str(p), str(p + 1), str(p + 10), str(p + 1000)]
    for digits in range(4, 19):                 # random numbers of every length
        for _ in range(8):
            values.append(str(rng.randrange(10 ** (digits - 1), 10 ** digits)))
    values += ["1000001", "1000000000001", "100001000", "10001", "100010", "20021",
               "1001001", "11000011"]
    values += ["0.5", "3.14", "5.10", "1.05", "0.0", "12.345", "100.01", "7.00",
               "1.999", "0.005", "0.004", "15.10", "1.567", "0.05", "2.5", "99.99",
               "1000000.75", "21.21", "101.1"]
    values += ["-1", "-0", "-0.5", "-15.5", "-1000001", "-21", "-3.14159"]
    values += ["1,234", "1,234.50", " 42 ", "0012"]
    values += ["", "1.", ".5", "--1", "1.2.3", "abc", "1e5", "+5",
               "1" + "0" * 18, "9" * 19]                    # the last two: 19 digits
    seen: set[str] = set()
    return [v for v in values if not (v in seen or seen.add(v))]


def main() -> None:
    langs = list(_LANG_MAP)
    cases = inputs()
    rows = 0
    with OUT.open("w", encoding="utf-8") as f:
        for lang in langs:
            nw, _display, currency = _LANG_MAP[lang]
            info = {"num2words": nw, "currency": currency}
            for financial in (False, True):
                for value in cases:
                    expected = number_to_text(value, info, financial=financial)
                    f.write(json.dumps({"lang": lang, "financial": financial,
                                        "input": value, "expected": expected},
                                       ensure_ascii=False) + "\n")
                    rows += 1
    print("wrote %d cases (%d inputs x %d languages x 2 modes) to %s"
          % (rows, len(cases), len(langs), OUT))


if __name__ == "__main__":
    main()
