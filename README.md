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

## Window (GUI): Drawing Set Builder

```
.venv\Scripts\pip install -e .[gui]      # once (a uv-made venv: uv pip install -e .[gui])
.venv\Scripts\dset-gui                   # or dset-gui "Clients\123 Main St\Drawing Set"
```

A project is its `.dset.yaml` file, the way a document is its `.docx`. The window starts on a page that
says so, with **New project…** (start from a folder of PDFs), **Open project…** (pick a `.dset.yaml`) and the
recent projects; dropping a `.dset.yaml` or its folder on the window opens it too. **Preview** shows the page order, coloured by source. **Build**
writes to the output folder and then checks the new build's sheets. **Output folder: Choose…** picks where
builds go and saves it in the recipe's `output:` line (relative to the project when inside it; the file name
part is kept; comments are untouched); **Open** shows it in Explorer.

**Input files** lists every source PDF as soon as a project opens: the file the recipe's pattern picks, its
folder, where it goes in the set, and (after a preview) its page count and where its sheet numbers come from.
A file the pattern can't find shows as missing. **Since last build** says whether each file is *new*, *unchanged* or *OLDER* than the one the last build used (each build records its inputs in the PDF's own metadata), and warns when a file was modified moments ago (*being written?*) or a newer PDF matching its name sits in its folder, the project folder or up to two folders above (*newer file nearby*). A red line beside Build sums up any warnings (hover it for details); Build doesn't ask, it notes them in the log. **Check output** compares the cover's Revit sheet index with
the PDF bookmarks. The log at the bottom times each step of a preview or build. To check again, pick the last build, the Revit
export or another PDF in the list at the top of **Check output** and click **Check** (Ctrl+K); the Output panel's
**Check** checks the last build, and dropping a PDF on the window checks it. Notes and warnings appear in the log at
the bottom. Shortcuts: F5 preview, Ctrl+B build, Ctrl+K check, Ctrl+O open, Ctrl+N new project.

**Editing the recipe.** Double-click a row in Input files (or select it and click **Edit…**) to change that
source: its folder (**Choose…**), its file pattern (**From a file…** picks a PDF and fills in a pattern that
also matches its later revisions, e.g. `*Civil*.pdf`), which match wins, pages, sheets to leave out, where its
sheet numbers come from and, for consultant sets, its placement (after / before / replace a Revit sheet or
pattern like `A*`, after a page number, start or end; the list offers the Revit export's sheet numbers). The
dialog shows which file the pattern finds as you type. **Add consultant…**, **Remove**, **Move up/down** and
**Project settings…** (project file location, project name, address, output file name, bookmarks, page labels) do the rest. Every save keeps the
recipe's comments and layout, is checked by reading the recipe back (a bad edit is undone), and runs a
new preview.

**New project…** starts a project in a folder of PDFs: it writes `<ADDRESS>.dset.yaml` (address from the
folder name, or its parent's when the folder is `Drawing Set`), picks the Revit export (named after the
project, with Revit page labels), and adds the consultant sets it recognises from file names (Civil, Struc,
T24, Survey, …) or, failing that, from their sheet numbers (mostly S-sheets → Structural). Default placements
never remove pages: if Revit already has copies of a consultant's sheets the log says so and suggests
**Replace**. It also writes `Build.cmd` and `Sheets.cmd` if missing. Everything is listed in the log.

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
name: Smith Residence           # optional; what the window calls the project (else the address)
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
