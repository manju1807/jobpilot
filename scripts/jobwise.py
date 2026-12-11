"""Jobwise CLI entry point.

Usage: python "${CLAUDE_PLUGIN_ROOT}/scripts/jobwise.py" <group> <verb> [options]
"""

import sys
from pathlib import Path

if sys.version_info < (3, 10):
    sys.stderr.write("Jobwise needs Python 3.10 or newer (found %d.%d).\n" % sys.version_info[:2])
    sys.exit(3)

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from jobwise.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
