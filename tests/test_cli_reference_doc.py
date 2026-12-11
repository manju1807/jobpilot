"""docs/cli-reference.md is generated from the argparse tree and must stay current."""

from __future__ import annotations

from conftest import REPO_ROOT

from jobwise import cli, clidoc

DOC = REPO_ROOT / "docs" / "cli-reference.md"


def test_cli_reference_is_up_to_date():
    expected = clidoc.render()
    assert DOC.read_text(encoding="utf-8") == expected, "run: python scripts/gen_cli_reference.py"


def test_cli_reference_covers_every_command():
    text = DOC.read_text(encoding="utf-8")
    for name in clidoc._subparsers(cli.build_parser()):  # noqa: SLF001
        assert f"\n## {name}\n" in text
    assert "### `job import`" in text
