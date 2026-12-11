"""Compile a rendered .tex to PDF with a TeX engine already on this machine.

Engines, in order: tectonic, xelatex, lualatex, pdflatex. Each is looked up on PATH
outside the current folder (`deps.which_outside_cwd`), run without a shell, with shell
escape off, in a temporary folder, under a timeout. When none is installed, the caller
tells the user to upload the .tex to Overleaf (compiler XeLaTeX) instead.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .. import deps
from ..output import ValidationError

ENGINES = ("tectonic", "xelatex", "lualatex", "pdflatex")
COMPILE_TIMEOUT_SECONDS = 180
LOG_TAIL_CHARS = 600
LATEX_FLAGS = ("-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape")


def find_engine() -> tuple[str, str] | None:
    """(engine name, executable path) of the first installed engine, or None."""
    for name in ENGINES:
        found = deps.which_outside_cwd(name)
        if found:
            return name, found
    return None


def _command(name: str, exe: str, source: Path, outdir: Path) -> list[str]:
    if name == "tectonic":
        return [exe, "--outdir", str(outdir), str(source)]  # tectonic never enables shell escape by default
    return [exe, *LATEX_FLAGS, f"-output-directory={outdir}", str(source)]


def compile_pdf(tex_path: Path, target: Path) -> dict:
    """Compile ``tex_path`` into ``target``. Returns {engine}; raises ValidationError on failure."""
    engine = find_engine()
    if engine is None:
        raise FileNotFoundError("no TeX engine installed")
    name, exe = engine
    with tempfile.TemporaryDirectory(prefix="jobwise-tex-") as tmp:
        work = Path(tmp)
        source = work / tex_path.name
        shutil.copyfile(tex_path, source)
        try:
            result = subprocess.run(_command(name, exe, source, work), cwd=work, capture_output=True,
                                    text=True, errors="replace", timeout=COMPILE_TIMEOUT_SECONDS, check=False)
        except subprocess.TimeoutExpired as exc:
            raise ValidationError(f"{name} did not finish within {COMPILE_TIMEOUT_SECONDS} s") from exc
        built = work / (source.stem + ".pdf")
        if result.returncode != 0 or not built.is_file():
            tail = (result.stdout + result.stderr)[-LOG_TAIL_CHARS:]
            raise ValidationError(f"{name} could not compile the resume: {tail.strip()}")
        shutil.copyfile(built, target)
    return {"engine": name}
