# SPDX-License-Identifier: AGPL-3.0-only
# Part of dset. Licensed under the GNU Affero General Public License v3.0; see LICENSE.

"""Stale-file checks: what the last build used, files being written, newer files nearby."""

import os
import shutil
import time
from pathlib import Path

import pikepdf
import pytest

from dset import assemble, freshness, recipe

DAY = 24 * 3600


def labelled_pdf(path: Path, ids: list[str]) -> Path:
    pdf = pikepdf.new()
    nums = pikepdf.Array()
    for i, sid in enumerate(ids):
        pdf.add_blank_page(page_size=(36 * 72, 24 * 72))
        nums.extend([i, pikepdf.Dictionary(P=pikepdf.String(f"{sid} - SHEET {i + 1}"))])
    pdf.Root.PageLabels = pikepdf.Dictionary(Nums=nums)
    pdf.save(path)
    return path


def age(path: Path, days: float) -> None:
    t = time.time() - days * DAY
    os.utime(path, (t, t))


@pytest.fixture
def project(tmp_path) -> Path:
    folder = tmp_path / "123 Main St" / "SHEET BUILD" / "Drawing Set"
    folder.mkdir(parents=True)
    labelled_pdf(folder / "123 MAIN ST.pdf", ["A0.0", "A1.0"])
    age(folder / "123 MAIN ST.pdf", 3)
    (folder / "123 MAIN ST.dset.yaml").write_text('primary:\n  file: "*123 MAIN ST.pdf"\n', encoding="utf-8")
    return folder


def build(folder: Path) -> Path:
    out = assemble.build(assemble.plan(recipe.load(folder)))
    age(out, 1)
    return out


def test_no_build_yet_means_no_status(project):
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.status == "" and not f.writing and not f.newer and f.warnings == []


def test_build_records_its_inputs(project):
    out = build(project)
    rec = freshness.read_record(out)
    assert Path(rec["primary"]["path"]) == (project / "123 MAIN ST.pdf").absolute()
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.status == "unchanged" and f.warnings == []


def test_a_re_export_is_new(project):
    build(project)
    src = project / "123 MAIN ST.pdf"
    labelled_pdf(src, ["A0.0", "A1.0", "A2.0"])
    age(src, 0.5)
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.status == "new" and "changed since the last build" in f.detail and f.warnings == []


def test_an_older_file_than_the_last_build_used_is_flagged(project):
    build(project)
    src = project / "123 MAIN ST.pdf"
    age(src, 10)  # e.g. an old copy restored, or the newer one moved away
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.status == "older"
    assert any("older than the file the last build used" in w for w in f.warnings)


def test_a_file_written_moments_ago_may_still_be_in_progress(project):
    os.utime(project / "123 MAIN ST.pdf")  # modified now
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.writing and any("may still be being written" in w for w in f.warnings)


def test_a_newer_export_two_folders_up_is_found(project):
    job = project.parent.parent
    newer = shutil.copy(project / "123 MAIN ST.pdf", job / "2026_1220_123 MAIN ST.pdf")
    age(Path(newer), 1)
    f = freshness.check(recipe.load(project))[freshness.PRIMARY]
    assert f.newer == [Path(newer)]
    assert any(str(job) in w and "2026_1220_123 MAIN ST.pdf" in w for w in f.warnings)


def test_builds_are_never_the_newer_file(project):
    r = recipe.load(project)
    out = build(project)
    age(out, 0)  # a build is always newer than its inputs
    assert freshness.check(r)[freshness.PRIMARY].newer == []
    assert out.name not in str(freshness.check(r))


def test_a_build_from_before_records_has_no_status(project):
    out = build(project)
    with pikepdf.open(out, allow_overwriting_input=True) as pdf:
        del pdf.docinfo[freshness.KEY]
        pdf.save(out)
    age(out, 1)
    assert freshness.check(recipe.load(project))[freshness.PRIMARY].status == ""
