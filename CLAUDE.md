# PDFDrawingSet (dset)

CLI that assembles a drawing set: the Revit sheet export plus consultant PDFs, ordered by a
`.dset.yaml` recipe. README.md covers usage; SPEC.md is the design spec.

* Package: `dset/` (entry point `dset.cli:main`). Python 3.10+, pikepdf, pymupdf, pyyaml, ruamel.yaml (recipe edits keep comments); GUI: PySide6 (`.[gui]`).
* Venv: `.venv\Scripts\pip install -e .`, run as `.venv\Scripts\dset`.
* Tests: `.venv\Scripts\python -m pytest`. `tests\test_sample_project.py` uses `test_projects\UA-Test Project-1.pdf`.
* Real client work lives outside the repo, in `D:\Projects\Clients\<project>\Drawing Set\`. The project-template
  `.cmd` files reach the runner as `..\..\..\Apps\PDFDrawingSet\scripts\`. `/Projects/` stays git-ignored as a
  safety net. Never commit client files, and never commit any PDF other than the checked sample project.
* Exit codes: 0 OK, 1 error (nothing written), 2 built with warnings.
* GUI look and packaging come from the `desktop-app-style` skill: `dset/gui/qt_common.py` and `packaging/*` are
  copies of its masters in `D:\Projects\UA-Revit\.claude\skills\desktop-app-style`; edit the master, copy, and
  `tests/test_shared_style.py` checks they match. App settings for the build: `[tool.desktop-app]` in pyproject.toml.
* Licence AGPL-3.0 (because of PyMuPDF). Remote: github.com/kardamom/PDFDrawingSet, branch `main`.
