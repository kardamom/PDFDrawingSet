# PDF Drawing Set (dset)

This tool combine PDFs of architectural drawing sets exported from Revit with PDFs produced by consultants (civil, structural, T24, survey…) and produces a single PDF checked for consistency ready for submission to municipal authorities.

It assumes there is a Revit sheet index on one of the first three sheets in the Revit export, and that index contains placeholders for the consultant sheets. The tool looks for consultant sheet sets in configurable locations and inserts them at the places indicated by the Revit index, along with appropriate PDF bookmarks and page labels. The index and output are checked for consistency.

Each set is saved as a project, so it can be rebuilt in one step whenever a consultant sends a new revision, or there us a new set from Revit.

The tool does nothing that cannot already be done in a decent PDF Editor, but it does so more quickly and reliably. It also helps avoid the temptation to embed consultant PDFs in Revit, where they are rasterized and awkward to maintain.

See [SPEC.md](SPEC.md) for the design.

Windows 10 or 11. A desktop app and a set of command line tools.

## Install

Run `PDF-Drawing-Set-<version>-setup.exe`. It installs for your user account without needing admin
rights, adds **PDF Drawing Set** to the Start menu, and puts it under **Open with** for `.yaml` files.
Windows may warn that the publisher is unknown, because the installer isn't code-signed: click **More info**,
then **Run anyway**. Uninstall it from Windows Settings > Apps.

## Run from source (developers)

Needs Python 3.10+.

```
python -m venv .venv
.venv\Scripts\pip install -e .[gui]
```

(In a venv made with uv, which has no pip: `uv pip install -e .[gui]`.)

Start the window with:

```
.venv\Scripts\dset-gui
```

`dset-gui "Clients\123 Main St\Drawing Set"` opens that project straight away.

### Projects

A project is defined by its `.dset.yaml` file. It says which PDFs to use, where
each goes in the set, and where the combined PDF is saved; the PDFs themselves stay where they are.

The window starts on a page that explains this, with:

- **New project…**: start from a folder of PDFs (see [New project](#new-project) below);
- **Open project…**: pick a `.dset.yaml` you made before;
- your **Recent projects**: click one to open it.

![The start page: New project, Open project and recent projects](docs/images/start-page.png)

Dropping a `.dset.yaml`, or its folder, on the window opens it too. Once a project is open, the list at the
top of the window switches between recent projects.

### Input files

As soon as a project opens, **Input files** lists every source PDF: the file the project picks, its
folder, where it goes in the set, and (after a preview) its page count and where its sheet numbers come
from. A file that can't be found shows as missing.

The **Project folder** line at the top is the folder that holds the project file; file patterns in the
project are looked for from there (**Open** shows it in Explorer). The **Folder** column says where each
file was found from that folder: *project folder*, *project folder\T24*, *2 folders up*,
*2 folders up\Structural*, or the full path when it's further away. Hover for the full path.

**Since last build** says whether each file is *new*, *unchanged* or *OLDER* than the one the last build
used (each build records its inputs in the PDF's own metadata). It also warns when a file was modified
moments ago (*being written?*, e.g. Revit is still exporting), or when a newer PDF matching its name sits
in its folder, the project folder or up to two folders above (*newer file nearby*). A red line beside
**Build** sums up any warnings; hover it for details. Build doesn't ask, it notes them in the log.

![An open project: Input files, Output and the page order](docs/images/project.png)

### Preview and build

- **Preview** shows the final page order in **Page order**, coloured by source. It runs on its own when
  a project opens and after every change.
- **Build** writes the combined PDF to the output folder and then checks it. Tick **Open when built** to
  open it in your PDF viewer.
- **Output: Choose…** picks where builds go (saved in the project, relative to it when inside it);
  **Open** shows the folder in Explorer. Builds are named with the date, and old ones are kept.
- **Open last build** opens the newest build.

A panel shows progress while a job runs, and the log at the bottom times each step.

### Checking

**Check output** compares the sheet index on the cover with the PDF's bookmarks, and lists every sheet
that is missing, extra or named differently. Problem rows are red; **Problems only** hides the rest.

A build checks itself. To check again, pick the last build, the Revit export or another PDF in the list at
the top of **Check output** and click **Check**. The Output panel's **Check** checks the last build, and
dropping a PDF on the window checks that PDF.

![Check output after a build, with three structural sheets the cover's sheet list doesn't include](docs/images/check-output.png)

### Editing a project

Double-click a row in Input files (or select it and click **Edit…**) to change that source:

- its folder (**Choose…**) and file pattern. **From a file…** picks a PDF and fills in a pattern that also
  matches its later revisions, e.g. `*Civil*.pdf`; the dialog shows which file the pattern finds as you
  type;
- which match wins when several do (newest, or last by name);
- pages to use and sheets to leave out;
- where its sheet numbers come from;
- for consultant sets, its placement: after, before or replacing a Revit sheet or a pattern like `A*`,
  after a page number, at the start or at the end. The list offers the Revit export's sheet numbers.

![Editing a consultant set: folder, file pattern, placement](docs/images/edit-source.png)

**Add consultant…**, **Remove** and **Move up/down** change the list of consultant sets. **Project
settings…** covers the project file's location (changing it moves the file and keeps its paths
pointing at the same PDFs), the project name, the address, the output file name, bookmarks and page
labels.

![Project settings](docs/images/project-settings.png)

Every save keeps the project file's comments and layout, is checked by reading the file back (a bad edit
is undone), and runs a new preview.

### New project

**New project…** asks for a folder of PDFs and writes a project file there, `<ADDRESS>.dset.yaml`. The
address comes from the folder name, or its parent's when the folder is called `Drawing Set`. It:

- picks the Revit export (named after the project, with Revit page labels);
- adds the consultant sets it recognises from their file names (Civil, Struc, T24, Survey, …) or, failing
  that, from their sheet numbers (mostly S-sheets means Structural);
- places each one without removing any pages. If Revit already has copies of a consultant's sheets, the
  log says so and suggests **Replace**;
- writes `Build.cmd` and `Sheets.cmd` (see [Command line](#command-line)) if they're missing.

Everything it guessed is listed in the log.

### Menus and shortcuts

**File** (New project, Open project, Open recent, Close project, Project settings), **Edit** (Undo),
**Build** (Preview, Build, Check, Open last build, Open output folder) and **Help** (User guide, Report a
problem, Open log folder, About). Shortcuts: F5 preview, Ctrl+B build, Ctrl+K check, Ctrl+O open project,
Ctrl+N new project, Ctrl+W close project, Ctrl+Z undo, F1 user guide.

Every change to a project is saved straight away. **Edit > Undo** puts the project file back as it was before
the last change, one step at a time, up to 30 steps, including a move of the project file. The history is
kept while the project is open.

**Help > About** shows the version, the licence and where the source is:

![The About box](docs/images/about.png)

### If something goes wrong

The app writes a log of what it did to `%LOCALAPPDATA%\PDF Drawing Set\logs\` (**Help > Open log folder**).
An unexpected error shows a dialog with the details, which **Copy details** puts on the clipboard for a
problem report (**Help > Report a problem**).

## What the Revit export needs

The Revit export is the core of the set, and the app reads two things from it: each page's **sheet number**
(to place the consultants' sets and to bookmark every page) and the **sheet list** on the cover (to check
the finished set, and to name consultant pages that have no name of their own). Both need a format the app
can read.

### One PDF of the whole set

Export every sheet into **one PDF**, in set order, with Revit's own PDF export. It labels each page with its
sheet number and name ("A1.0 - FLOOR PLAN"), which is where the app reads sheet numbers first. Without page
labels it uses the PDF's bookmarks, and failing those, the title-block text on each page (there it only
recognises numbers with a dot, like A2.1). **Input files** shows which it used under *Sheet numbers from*;
*none found* means none of the three worked.

### Sheet numbers

A sheet number is 1 to 4 capital letters, optionally followed by digits, then parts separated by `.` or `-`:
`A0.0`, `A1.1.2`, `A101`, `C-0.1`, `S2.01`, `T24-1.1`, `A1.0-W1`, `T24-a`, `GN`. In a label or bookmark it
comes first, followed by ` - `, `:` or a space and then the sheet name. Not read as sheet numbers: a
lower-case start (`a1.0`), a space inside (`A 1.0`) and a word after the dash (`A-North`).

### The sheet list on the cover

- **Where:** on one of the first three pages of the Revit export (normally the cover sheet).
- **Real text:** the list must be text in the PDF, not an image or text converted to lines, or the app can't
  read it.
- **Headings:** a heading over the sheet-number column, `NUMBER`, `SHEET NUMBER`, `SHEET NO.`, `NO.`, `SHEET`
  or `NAME`, with a sheet-name heading to its right on the same line, `SHEET NAME`, `NAME`, `SHEET TITLE`,
  `TITLE` or `DESCRIPTION`. Both headings may also be one line of text, like `NUMBER NAME`.
- **Columns:** sheet numbers left-aligned under their heading, all in the same font and size; each name on
  the same row to the right of its number. A name may wrap onto the next line.
- **Split lists:** a long list can be split into side-by-side tables, each with its own headings.
- **One list:** the rows run on without big gaps; a gap of more than about four rows ends the list.
- **Each sheet once:** a sheet number listed twice is reported, and the list is then not used to name
  consultant pages.
- **Unused sheets:** a name of `NOT USED`, `INTENTIONALLY BLANK`, `N/A`, `VOID` or `DELETED` means no page is
  expected for that number.
- **Consultants' sheets** belong in the list too: their numbers and names are what the check compares with,
  and what names consultant pages that have none.

Revit's sheet list schedule, placed on the cover with *Sheet Number* and *Sheet Name* columns, does all of
this.

### When it doesn't match

- **No list found:** Check output says so ("no sheet index found on the first 3 page(s)…"), and builds still
  work, without the check or the naming.
- **Problems in the check:** each problem row is red in Check output, with a status from the list below.

### Check output messages

The check compares two lists: the **Revit sheet index** (the sheet list on the cover) and the PDF's
**bookmarks** (its own list of sheets, shown in a PDF viewer's sidebar; the build makes one for every
sheet). Each row gets one of these statuses; hover a status in the window to see its meaning.

| Status | Problem? | What it means, and what to do |
|---|---|---|
| OK | no | Listed in the Revit sheet index and in the PDF, with the same name. |
| OK (sheet number only in the PDF) | no | In the PDF, but its bookmark has only the sheet number, so there's no name to compare. |
| Not used, no page expected | no | The index marks the sheet NOT USED (or similar) and the PDF has no page for it. |
| Missing from the PDF | yes | Listed in the index, but no page has this sheet number. Check the sheet was exported from Revit, or that the consultant's set with it is in the project. |
| Broken link in the PDF | yes | The sheet's bookmark leads to a page that isn't in the file. Build again; for a consultant's PDF, ask for a new copy. |
| In the PDF, but the Revit sheet index says not used | yes | Update the sheet list in Revit, or take the sheet out of the set. |
| Name differs from the Revit sheet index | yes | Both names are shown. Usually it was renamed in one place only: correct it in Revit or ask the consultant. |
| Not in the Revit sheet index | yes | The PDF has this sheet but the index doesn't list it. Add it to the sheet list in Revit, or take it out of the set. |
| No sheet number | yes | A page whose bookmark has no sheet number dset can read, so it can't be matched. Check the consultant's set has sheet numbers. |

"…, and a broken link" after the last two means the bookmark also leads to a missing page.

The summary under the table (and in the log) groups the problems under these headings: *In the Revit sheet
index but missing from the PDF*, *In the PDF but not in the Revit sheet index*, *Name differs between the
Revit sheet index and the PDF*, *Listed more than once in the Revit sheet index*, *In the PDF more than
once*, *In the PDF, but the Revit sheet index says not used*, *Broken links in the PDF*, *Pages without a
sheet number*, and *Out of order* (the PDF's page order differs from the index). The command line's
`dset sheets` prints the same statuses and headings.

## The project file

Projects can also be written or edited by hand in any text editor. Paths are relative to the project file.

```yaml
name: Smith Residence           # optional; what the window calls the project (else the address)
address: 123 MAIN ST            # optional; defaults to the project folder name
output: "pdf_out/{date:%Y_%m%d}_{address} - COMBINED.pdf"   # optional; this is the default

primary:
  file: "*123 MAIN ST.pdf"               # the Revit export; newest matching file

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
the index, but only when the index lists exactly that many sheets between their neighbours.
Otherwise they are left alone and the build says why.

## Command line

Everything the window builds can also be built from the command line, and the other way round: both
use the same project files. A project folder or its `.dset.yaml` file can be given wherever RECIPE
appears.

```
dset preview RECIPE                 # show the final page order, write nothing
dset build   RECIPE [--open]        # build the combined PDF into the output folder
dset purge   RECIPE --keep 5        # list outputs that would be deleted (all but the newest 5)
dset purge   RECIPE --keep 5 --yes  # actually delete them
dset sheets  RECIPE                 # cover's sheet index vs PDF bookmarks of the newest build
dset sheets  RECIPE --master        # ... of the Revit export instead
dset sheets  some.pdf               # ... of any PDF
dset inspect some.pdf               # what sheet numbers does the tool see?
```

(Run as `.venv\Scripts\dset` unless the venv is activated.) `purge` only touches files in the output
folder that match the project's output name. Exit code 0 = OK, 1 = error (nothing written), 2 = built
with warnings / discrepancies found.

**Double-click helpers.** Each project folder can hold `Build.cmd` and `Sheets.cmd`, which run
`dset build` and `dset sheets` in a console window. New project writes them; they are also in
`project-template\`. Window size and colours are set once in `scripts\dset-window.cmd` (`COLS`, `ROWS`,
`COLOUR` at the top). They expect this layout, with the repository at `Apps\PDFDrawingSet`:

```
Projects\
├── Apps\PDFDrawingSet\                 this repository
└── Clients\123 Main St\Drawing Set\    one folder per project
    ├── 123 MAIN ST.dset.yaml       project file
    ├── Build.cmd, Sheets.cmd       double-click helpers
    ├── 123 MAIN ST.pdf             Revit export
    ├── …(Civil).pdf                consultant PDFs
    └── pdf_out\                    combined sets, dated; old ones are kept
```

Project folders live outside this repository, so real client work never ends up in it.

## Building the installer

`packaging\installer.cmd` builds `dist\installer\PDF-Drawing-Set-<version>-setup.exe` (about 45 MB). The
**version** is set in one place, `__version__` in `dset\__init__.py`; the **author** (name and email) is
the `authors` line in `pyproject.toml`. Both go into the installer, Windows' Apps list and the `.exe` files'
Properties > Details. It needs, once:

- PyInstaller: `.venv\Scripts\pip install -e .[gui,build]` (or `uv pip install -e .[gui,build]`);
- Inno Setup 6: `winget install JRSoftware.InnoSetup`.

It first runs `packaging\build.cmd`, which makes `dist\PDF Drawing Set\`: a folder that runs without
Python, with the window app (`PDF Drawing Set.exe`) and the command line (`dset.exe`) side by side, about
130 MB (`packaging\app.spec`). Then it wraps that folder with `packaging\installer.iss`. Everything about
the app that the build needs (name, icon, entry points, the installer's identity, Open with) is in the
`[tool.desktop-app]` section of `pyproject.toml`.

The look (`dset\gui\qt_common.py`) and the five `packaging\` files are copies of the shared
**desktop-app-style** skill (in the private UA-Revit repository), so other apps can look and install the
same way. Don't edit the copies: change the skill's master and copy it here; `tests\test_shared_style.py`
fails when they differ (and is skipped where the skill isn't present).

In a project made by the installed app, `Build.cmd` and `Sheets.cmd` call that app's own `dset.exe`.
Windows associates files by their last extension only, so `.dset.yaml` can't open the app on a
double-click without taking over every `.yaml` file; the installer adds it to **Open with** instead.

The app is AGPL-licensed: when you hand out the installer, also point people to the source
(github.com/kardamom/PDFDrawingSet).

## Screenshots

The README's pictures come from `.venv\Scripts\python docs\make_screenshots.py`. It builds the made-up
123 Main St project from the sample PDF in `build\demo\` (removed afterwards), draws each screen
off-screen and writes `docs\images\*.png`. Run it after changing the window, and commit the new pictures.
Tooltips and open menus can't be captured this way.

## Tests

```
.venv\Scripts\python -m pytest
```

The unit tests generate their own PDFs. `test_projects\` holds a sample Revit export used by the
end-to-end tests in `tests\test_sample_project.py` (skipped if the PDF is missing).

## Licence

GNU Affero General Public License v3.0; see [LICENSE](LICENSE). (dset uses PyMuPDF, which is AGPL.)
