"""Regenerate docs/cli-reference.md from the Jobwise CLI's argparse tree.

Usage: python scripts/gen_cli_reference.py [--check]

With --check, exit 1 when the file is out of date instead of writing it.
"""

import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from jobwise import clidoc  # noqa: E402

TARGET = _SCRIPTS_DIR.parent / "docs" / "cli-reference.md"


def main(argv: list[str]) -> int:
    text = clidoc.render()
    current = TARGET.read_text(encoding="utf-8") if TARGET.is_file() else ""
    if "--check" in argv:
        if current != text:
            sys.stderr.write(f"{TARGET} is out of date: run python scripts/gen_cli_reference.py\n")
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
