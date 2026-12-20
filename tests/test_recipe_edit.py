# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Changing a recipe in place: only the line concerned changes; comments and layout survive."""

from pathlib import Path

import pytest

from dset import DsetError, recipe

HEAD = "# A project recipe\n\naddress: 123 MAIN ST          # used in the output name\n\n"
BODY = 'primary:\n  # the Revit export\n  file: "*123 MAIN ST.pdf"\n\ninserts:\n'


def write(tmp_path: Path, text: str, newline: str = "\n") -> Path:
    folder = tmp_path / "123 Main St"
    folder.mkdir(exist_ok=True)
    p = folder / "123 MAIN ST.dset.yaml"
    p.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return p


def test_replaces_folder_keeps_name_and_comment(tmp_path):
    p = write(tmp_path, HEAD + 'output: "pdf_out/{date:%Y_%m%d}_{address}_PC1.pdf"   # issued sets\n' + BODY)
    r = recipe.set_output_folder(p, tmp_path / "123 Main St" / "Issued" / "Permit")
    assert r.output == "Issued/Permit/{date:%Y_%m%d}_{address}_PC1.pdf"
    text = p.read_text(encoding="utf-8")
    assert 'output: "Issued/Permit/{date:%Y_%m%d}_{address}_PC1.pdf"   # issued sets\n' in text
    assert text.startswith(HEAD) and text.endswith(BODY)


def test_folder_outside_project_is_absolute(tmp_path):
    p = write(tmp_path, HEAD + "output: 'pdf_out/{address}.pdf'\n" + BODY)
    out = tmp_path / "Shared" / "Sets"
    r = recipe.set_output_folder(p, out)
    assert r.output == f"{out.resolve().as_posix()}/{{address}}.pdf"
    assert r.output_path().parent == out.resolve()


def test_project_folder_itself(tmp_path):
    p = write(tmp_path, HEAD + "output: pdf_out/{address}.pdf\n" + BODY)
    r = recipe.set_output_folder(p, p.parent)
    assert r.output == "{address}.pdf"
    assert r.output_path() == p.parent / "123 MAIN ST.pdf"


def test_missing_output_line_is_added_after_address(tmp_path):
    p = write(tmp_path, HEAD + BODY)
    r = recipe.set_output_folder(p, p.parent / "Out")
    assert r.output == "Out/" + recipe.DEFAULT_OUTPUT.split("/")[-1]
    lines = p.read_text(encoding="utf-8").splitlines()
    i = next(i for i, l in enumerate(lines) if l.startswith("address:"))
    assert lines[i + 1].startswith('output: "Out/')
    assert lines[i + 2] == ""  # the blank line that followed address: is still there


def test_missing_output_and_address_goes_before_primary(tmp_path):
    p = write(tmp_path, "# notes\n" + BODY)
    recipe.set_output_folder(p, p.parent / "Out")
    text = p.read_text(encoding="utf-8")
    assert text.startswith('# notes\noutput: "Out/')
    assert text.index("output:") < text.index("primary:")


def test_windows_line_endings_kept(tmp_path):
    p = write(tmp_path, HEAD + "output: pdf_out/{address}.pdf\n" + BODY, newline="\r\n")
    recipe.set_output_folder(p, p.parent / "Out")
    raw = p.read_bytes()
    assert b'output: "Out/{address}.pdf"\r\n' in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_braces_in_folder_name_stay_literal(tmp_path):
    p = write(tmp_path, HEAD + "output: pdf_out/{address}.pdf\n" + BODY)
    r = recipe.set_output_folder(p, p.parent / "Sets {old}")
    assert r.output_path() == p.parent / "Sets {old}" / "123 MAIN ST.pdf"


def test_multiline_output_is_refused_and_file_untouched(tmp_path):
    text = HEAD + "output: >\n  pdf_out/{address}.pdf\n" + BODY
    p = write(tmp_path, text)
    with pytest.raises(DsetError, match="change it by hand"):
        recipe.set_output_folder(p, p.parent / "Out")
    assert p.read_text(encoding="utf-8") == text
