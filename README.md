# dset — drawing set assembler

Combines your Revit sheet set with consultant PDFs (civil, structural, T24, survey…) using a saved
recipe, so a set can be rebuilt in one step whenever anything changes. See [SPEC.md](SPEC.md).

Windows, Python 3.10+.

## Setup (once)

```
python -m venv .venv
.venv\Scripts\pip install -e .
```

## Workflow

Project folders live outside this repository, so real client work never ends up in it. The
double-click helpers expect this layout, with the repository at `Apps\PDFDrawingSet`:

```
Projects\
├── Apps\PDFDrawingSet\                 this repository
└── Clients\123 Main St\Drawing Set\    one folder per project
    ├── 123 MAIN ST.dset.yaml       recipe
    ├── Build.cmd, Sheets.cmd       double-click helpers (copied from project-template\)
    ├── 123 MAIN ST.pdf             Revit export (master)
    ├── …(Civil).pdf                consultant PDFs
    └── pdf_out\                    combined sets, dated; old ones are kept
```

1. Create a project: copy `project-template\` to `Clients\<project name>\Drawing Set\` and edit the recipe.
2. Export from Revit into the project folder (consultant PDFs go there too).
3. Double-click `Build.cmd` (or run `dset build "Clients\123 Main St\Drawing Set"`), then `Sheets.cmd` to
   check the result against the cover's sheet index. Window size and colours are set once in
   `scripts\dset-window.cmd` (`COLS`, `ROWS`, `COLOUR` at the top).
4. Take the result from `pdf_out\` (e.g. drag it into Google Drive on the web).

## Window (GUI)

```
.venv\Scripts\pip install -e .[gui]      # once (a uv-made venv: uv pip install -e .[gui])
.venv\Scripts\dset-gui                   # or dset-gui "Clients\123 Main St\Drawing Set"
```

The window starts empty: pick a project from the recent list, click **Open project…**, or drop a project
folder (or its `.dset.yaml`) on the window. **Preview** shows the page order, coloured by source. **Build**
writes to the output folder and then checks the new build's sheets. **Output folder: Choose…** picks where
builds go and saves it in the recipe's `output:` line (relative to the project when inside it; the file name
part is kept; comments are untouched); **Open** shows it in Explorer.

**Input files** lists every source PDF as soon as a project opens: the file the recipe's pattern picks, its
folder, where it goes in the set, and (after a preview) its page count and where its sheet numbers come from.
A file the pattern can't find shows as missing. **Check output** compares the cover's Revit sheet index with
the PDF bookmarks. The log at the bottom times each step of a preview or build. The **Sheets** buttons check the newest build, the Revit
export, or any other PDF (dropping a PDF on the window does the same). Notes and warnings appear in the log at
the bottom. Shortcuts: F5 preview, Ctrl+B build, Ctrl+O open.

## Commands

A project folder or its `.dset.yaml` file can be given wherever RECIPE appears.

```
dset preview RECIPE                 # show the final page order, write nothing
dset build   RECIPE [--open]        # build the combined PDF into pdf_out\
dset purge   RECIPE --keep 5        # list outputs that would be deleted (all but the newest 5)
dset purge   RECIPE --keep 5 --yes  # actually delete them
dset sheets  RECIPE                 # Revit sheet index vs PDF bookmarks of the newest output
dset sheets  RECIPE --master        # ... of the Revit export instead
dset sheets  some.pdf               # ... of any PDF
dset inspect some.pdf               # what sheet numbers does the tool see?
```

(Run as `.venv\Scripts\dset` unless the venv is activated.)
`purge` only touches files in `pdf_out\` that match the recipe's output name.

Exit code 0 = OK, 1 = error (nothing written), 2 = built with warnings / discrepancies found.

## Recipe

```yaml
address: 123 MAIN ST            # optional; defaults to the project folder name
output: "pdf_out/{date:%Y_%m%d}_{address} - COMBINED.pdf"   # optional; this is the default

primary:
  file: "*123 MAIN ST.pdf"               # newest matching file

inserts:
  - name: Civil
    file: "*(Civil).pdf"
    position: { replace: "C-*" }         # swap Revit's C-sheets for the stamped set
  - name: Structural
    file: "*Structural*.pdf"
    position: { after: "A*" }            # after the last A-sheet
```

Positions: `start`, `end`, `{before: X}`, `{after: X}`, `{replace: X}`, `{after_page: N}`.
`X` is a sheet number (`A5.4`) or pattern (`A*`, `C-*`); `before` uses the first match, `after` the last.

Per-file options: `pages: "2-end"`, `exclude: "1"`, `pick: newest | name`,
`sheet_ids: auto | labels | bookmarks | text | none`.

Options: `bookmarks: flat | grouped | none`, `page_labels: true | false`, `names_from_index: true | false`.

With `names_from_index` (on by default) consultant bookmarks are named from the cover's sheet index:
a sheet number with no name gets the index name, and pages with no sheet number are numbered from
the index — but only when the index lists exactly that many sheets between their neighbours.
Otherwise they are left alone and the build says why.

## Tests

```
.venv\Scripts\python -m pytest
```

The unit tests generate their own PDFs. `test_projects\` holds a sample Revit export used by the
end-to-end tests in `tests\test_sample_project.py` (skipped if the PDF is missing).

## Licence

GNU Affero General Public License v3.0 — see [LICENSE](LICENSE). (dset uses PyMuPDF, which is AGPL.)
