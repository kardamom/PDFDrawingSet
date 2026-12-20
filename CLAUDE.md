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
* Licence AGPL-3.0 (because of PyMuPDF). Remote: github.com/kardamom/PDFDrawingSet, branch `main`.
