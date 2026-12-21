# DrawingSet Assembler — Specification (v0.1 draft)

A tool for assembling architectural drawing sets from a primary (architect-authored) PDF plus consultant PDFs (structural, civil, Title 24, survey, etc.), inserted at defined points. The defining requirement is **repeatability**: a set is described once in a saved *recipe*, then rebuilt in one step whenever any source changes.

---

## 1. Problem & goals

**Today:** each issue (progress set, permit, resubmittal, CDs) requires manually merging PDFs in Acrobat/Bluebeam, finding the right insertion points, and redoing it all when any consultant sends a revision.

**Goals**
1. Describe a drawing set once; rebuild it in one action (command or button).
2. Insert consultant sheets at positions that **survive changes to the primary set** (adding/removing sheets must not break insertion points).
3. Pick up the latest consultant files automatically when they're dropped into a folder.
4. Keep a record of exactly what went into each issued set.
5. Never degrade drawing quality — no rasterizing, preserve vectors, layers, and hyperlinks.
6. Start as a command-line tool; grow into a simple Windows desktop app using the same core.

**Non-goals (for now)**
- Editing drawing content, title blocks, or markups.
- Generating/updating the sheet index on the cover sheet (possible later; see §9).
- Cloud features, multi-user collaboration.

---

## 2. Core concepts

| Term | Meaning |
|---|---|
| **Recipe** | A saved project file (`*.dset.yaml`) describing sources, insertion points, and output. The thing you rebuild from. |
| **Primary** | The architect's PDF set — the backbone everything is inserted into. |
| **Insert** | A consultant PDF (or selected pages of it) plus *where* it goes. |
| **Anchor** | A position in the primary set: before/after a sheet number, after page N, start, or end. |
| **Sheet ID** | A sheet number such as `A2.1`, `S-101`, `T24-1`. Used as a stable anchor. |
| **Build** | Running a recipe to produce the combined PDF plus a manifest. |
| **Manifest** | A small record written next to each output listing every source file, its date/hash, and the final page order. |

---

## 3. Recipe file

Plain-text YAML so it's readable, hand-editable, and can sit in the project folder alongside the drawings. Paths are relative to the recipe file, so a project folder can move (e.g. to a different drive or synced folder) without breaking.

```yaml
project: Smith Residence
set_name: Permit Set
output: "Issued/{project} - {set_name} - {date:%Y-%m-%d}.pdf"

primary:
  file: "Revit Export/Smith_Arch.pdf"
  sheet_ids: bookmarks        # bookmarks | text | none  (how sheet numbers are found)

inserts:
  - name: Survey
    file: "Consultants/Survey/*.pdf"     # wildcard → newest matching file is used
    position: { after: "A0.1" }

  - name: Civil
    file: "Consultants/Civil/Smith_Civil_*.pdf"
    pages: "2-end"                        # skip the consultant's cover sheet
    position: { before: "A1.1" }

  - name: Structural
    file: "Consultants/Structural/latest.pdf"
    position: { after: "A*" }             # after the last A-sheet, wherever it ends up

  - name: Title 24
    file: "Consultants/T24/T24 Report.pdf"
    position: end

options:
  bookmarks: grouped        # grouped | keep | none
  on_missing_file: error    # error | skip-with-warning
  manifest: true
```

### 3.1 Anchors (insertion positions)

| Anchor | Meaning |
|---|---|
| `start` / `end` | Beginning or end of the set. |
| `before: <sheet>` / `after: <sheet>` | Relative to a named sheet in the primary set. **Recommended** — survives sheets being added or removed. |
| Patterns | `before`/`after`/`replace` accept patterns: `after: "A*"` = after the last A-sheet; `before` uses the first match; `replace: "C-*"` removes every match. |
| `after_page: <n>` | After page *n* of the primary. Simple but brittle; the tool warns when it's used. |
| `replace: <sheet or pattern>` | Remove matching sheets from the primary set and put the insert in their place (e.g. Revit's image copies of an older civil set). |

Multiple inserts at the same anchor are placed in the order listed in the recipe.

### 3.2 Finding sheet numbers

Sheet-based anchors need to know which page is which sheet. The primary set is exported from Revit with a bookmark per sheet, so **bookmarks are the primary method**:

1. **Bookmarks (default)** — the sheet number is parsed from each Revit bookmark title (e.g. `A2.1 - Floor Plan`). The parsing pattern is configurable (`sheet_id_pattern:` regex) in case the export naming differs; the default is tuned against a real Revit export from your projects.
2. **Text extraction** *(Phase 4, only if ever needed)* — search page text for a sheet-number pattern.
3. **None** — only page-number anchors are available.

Consultant files are one PDF per discipline and are inserted as a block, so they don't need sheet detection; their own bookmarks (if any) are carried over.

The `inspect` command (§5) shows what was detected so you can confirm before relying on it.

### 3.3 Source file selection

- An exact path, or
- A wildcard pattern; if several files match, one is chosen and reported (e.g. `Structural: using S-Set_2026-11-08.pdf (newest of 3)`). Selection rule per insert via `pick:`:
  - `newest` (default) — most recently modified file;
  - `name` — last in name order, for consultants who put dates/revision numbers in file names. Useful because Google Drive sync can make file modified dates misleading.
- Files that are clearly not real sources are ignored when matching: Google Drive temp/partial files, `desktop.ini`, `~$` lock files, and the tool's own outputs.
- Google Drive conflict copies (`… (1).pdf`) are flagged as a warning rather than silently picked.
- `pages:` selects a subset: `"all"`, `"3-12"`, `"1,3,5-end"`, or `exclude: "1"`.
- A per-insert `rotate:` option fixes consultants' sheets that arrive sideways.

---

## 4. Build behavior

1. Load the recipe; resolve every file path/wildcard.
2. Validate (all before writing anything):
   - files exist and open fully (catches files Google Drive is still syncing); encrypted/password-protected files reported clearly;
   - every anchor resolves to exactly one location (missing or duplicate sheet numbers are errors).
3. Assemble pages losslessly: copy page objects as-is (vectors, fonts, layers/OCGs, annotations, links preserved). No re-rendering.
4. **Engineer stamps and signatures must stay visible.** Verification is visual only, so digital-signature validity doesn't matter, but the *appearance* of stamps, signature images, and signature fields must render in the combined set. Signature/form-field annotations whose appearance could be lost when separated from their original file are flattened into the page content. This is covered by tests using stamped consultant samples.
5. Bookmarks:
   - `keep` — carry each file's bookmarks over, in place;
   - `grouped` — top-level bookmark per insert/discipline (e.g. "Structural") containing that file's bookmarks; for primary sheets, keep the existing per-sheet bookmarks;
   - `none` — no bookmarks.
6. Write the output to a temporary file in the local (non-synced) temp folder, then move it into place, so a failed build never leaves a half-written PDF, never clobbers the previous one, and Google Drive never uploads a partial file. If the target is open in another program (e.g. Bluebeam locks it) or locked by sync, retry briefly, then report that plainly.
7. Write the manifest (§4.2).
8. Print a summary: page count, source files used, warnings.

### 4.1 Warnings (non-fatal)

- Page sizes that differ from the primary set (e.g. an 8.5×11 T24 report inside a 24×36 set — often expected, but worth flagging).
- A source file that is older than the last build used (possible accidental rollback).
- `after_page` anchors in use.
- Unusually large output size.
- A wildcard matched a Google Drive conflict copy.

### 4.1a Google Drive considerations

Projects live on a mirrored Google Drive folder, which may have a different absolute path on different machines. Hence:
- all recipe paths are relative to the recipe file (absolute paths allowed but discouraged);
- manifests store relative paths plus hashes, so change detection works across machines;
- no lock files or hidden working files are left in the synced folder.

### 4.2 Manifest and change tracking

Next to each output, write `<output name>.manifest.json` (and optionally a human-readable `.txt`):

- build date/time, recipe used;
- each source: path, modified date, size, SHA-256 hash, pages used;
- final page order: output page → source file, source page, sheet ID.

On every build, compare with the previous manifest and report what changed, e.g.:

```
Changes since last build (2026-11-03):
  Structural   updated  (S-Set_2026-11-08.pdf replaces S-Set_2026-10-30.pdf)
  Primary      updated  (+2 sheets: A3.4, A3.5)
  Civil        unchanged
```

This answers the recurring question "what version of the structural went out with the permit set?"

---

## 5. Command-line interface (Phase 1)

Program name `dset` (placeholder).

| Command | Purpose |
|---|---|
| `dset new <recipe>` | Create a starter recipe, optionally pre-filled by pointing at a primary PDF and consultant folders. |
| `dset inspect <file.pdf>` | List pages, sizes, bookmarks, and detected sheet IDs. |
| `dset preview <recipe>` | Dry run: show the final page order and resolved files without writing a PDF. |
| `dset build <recipe>` | Build the combined PDF and manifest. |
| `dset build <recipe> --open` | Build then open the result in the default PDF viewer. |
| `dset diff <recipe>` | Show what changed in the sources since the last build. |

Flags: `--output <path>` (override), `--set-name "<name>"` (override for one build, e.g. "Plan Check Resubmittal 2"), `--quiet`, `--verbose`.

Exit codes: 0 = success, 1 = build error, 2 = success with warnings — so it's scriptable (e.g. a desktop shortcut or a batch file that rebuilds several sets).

Example preview output:

```
Smith Residence — Permit Set  (47 pages)
  1  A0.0   Cover Sheet                 primary p1
  2  A0.1   General Notes               primary p2
  3  —      Topographic Survey          Survey  p1    ← SurveyTopo_2026-10-12.pdf
  4  C1     Grading Plan                Civil   p2
  …
```

---

## 6. Graphical interface (Phase 3)

A single-window Windows desktop app using the same engine and the same recipe files — anything built in the GUI can be rebuilt from the command line and vice-versa.

**Main window**
- **Left — Recipe:** primary file at top; list of inserts below, each showing name, resolved file (with its date), page selection, and anchor. Add via file picker or drag-and-drop a PDF onto the window. Reorder by dragging.
- **Right — Set preview:** the final page sequence as a list (sheet ID, title, source, colour-coded by source) with optional page thumbnails. Dragging an insert to a new place in this list sets its anchor (defaulting to a sheet-based anchor).
- **Bottom — Status:** validation messages, warnings, "changed since last build" summary.
- **Toolbar:** Build, Build & Open, Open Output Folder, Recent Projects.

**Anchor editor:** pick "Before/After sheet…" from a dropdown of detected sheet numbers, or "Replace sheet…", or "After page…".

**Conveniences**
- Recent recipes list on start; double-clicking a `.dset.yaml` opens the app.
- Badge on any insert whose source file is newer than the last build.
- Optional "watch" mode: rebuild automatically when a source file changes.

---

## 7. Technical approach

| Area | Choice | Reason |
|---|---|---|
| Language | Python 3.12+ | Mature PDF libraries; fast to iterate; easy packaging. |
| PDF engine | **pikepdf** (qpdf) | Lossless page copying, robust with large/odd CAD-exported files, handles bookmarks and page labels. |
| Thumbnails / visual checks | PyMuPDF (or pypdfium2) | Page thumbnails for the GUI and render-based tests that stamps remain visible. PyMuPDF is AGPL — fine for personal/in-house use; pypdfium2 is the permissive alternative. |
| Recipe format | YAML (ruamel.yaml, preserves comments) | Human-editable, comments survive GUI edits. |
| CLI | Typer or argparse | |
| GUI | PySide6 (Qt) | Native-feeling Windows app, drag-and-drop, thumbnail views. |
| Packaging | PyInstaller → single `.exe` | No Python install needed to run. |
| Tests | pytest with small generated PDFs | Cover anchors, page ranges, bookmarks, replace, manifests. |

Architecture: one **core library** (recipe parsing, resolution, validation, assembly, manifest) with thin **CLI** and **GUI** front-ends over it. No logic lives only in a front-end.

Performance target: a 200-sheet set with 4–6 consultant files builds in under ~10 seconds on a typical workstation; memory use proportional to page count, not file size.

---

## 8. Phased delivery

**Phase 1 — Usable CLI** ✅ *built 2026-11-13*
- Recipe file; `build`, `preview`, `inspect`.
- Anchors: `start`, `end`, `after_page`, `before`/`after`/`replace` by sheet number or pattern.
- Sheet numbers from page labels, bookmarks, or title-block text.
- Page ranges, wildcard → newest/name file selection, Drive temp/conflict-file handling.
- Rebuilt bookmarks (`flat`/`grouped`/`none`) and page labels; Revit hyperlinks kept working; consultant layers merged; form fields flattened; atomic write via local temp.

**Phase 2 — Robust & repeatable**
- Manifests; `diff` and change summary; warnings in §4.1.
- `new` command; single-exe packaging.

**Phase 3 — GUI**
- *Stage 1, runner window* ✅ *built 2026-12-19* (`dset-gui`, `dset/gui/`): starts with no project; open one (picker, recent list, or drop), Preview, Build (then checks the new build's sheets), Sheets of the newest build / Revit export / any PDF (since 2026-12-20 a Check list and button in the Check output tab, not toolbar buttons), open output folder / newest build; choose the output folder (written into the recipe's `output:` line, one line edited in place so comments survive). Page order coloured by source; sheet check with problem rows highlighted and a "problems only" filter; message log. Jobs run on a background thread. Recipes are not edited yet.
- Stage 2: packaging (PyInstaller), shortcut, `.dset.yaml` file association. *App folder built 2026-12-20*: `packaging\build.cmd` + `packaging\dset.spec` (since 2026-12-21 the generic `packaging\app.spec` from desktop-app-style) make `dist\PDF Drawing Set\` with `PDF Drawing Set.exe` (window, no console) and `dset.exe` (command line) sharing one copy of Python, Qt and the PDF libraries, ~130 MB (Qt's software OpenGL and translations and PyMuPDF's layout add-on and developer files are left out). The bundled `dset-window.cmd` uses the `dset.exe` beside it; New project in the packaged app writes Build.cmd/Sheets.cmd that point at it by absolute path. *Installer built 2026-12-20*: `packaging\installer.iss` (Inno Setup 6) via `packaging\installer.cmd` makes `dist\installer\PDF-Drawing-Set-<version>-setup.exe` (~43 MB): per-user install, no admin (all users optional), Start-menu shortcut (desktop optional), uninstaller. `.dset.yaml` can't have its own association (Windows uses the last extension), so the app is added to Open with for `.yaml` without becoming the default. Unsigned: SmartScreen warns on first run. Still to do: a GitHub Release (optionally built by a GitHub Action on a version tag).
- *Stage 3, recipe editing* ✅ *built 2026-12-20* (`dset/recipe_edit.py`, `dset/gui/editor.py`): edit any source (folder, file pattern with live match, pick, pages, exclude, sheet-number method, placement from the Revit export's detected sheet numbers), add / remove / reorder consultant sets, project settings. Edits go through ruamel.yaml; lines an edit doesn't touch are written back byte-for-byte, then the recipe is reloaded and restored on error. **New project** writes a recipe for a folder of PDFs: Revit export = the file named after the project with the most page labels, not a consultant set; consultants by file-name keyword, else by majority sheet-number prefix; default placements never `replace` (overlaps are reported with a suggestion). Still to do: newer-than-last-build badges.
- Stage 4: thumbnails, drag-to-reorder in the preview, change summary.

**Phase 4 — Nice-to-haves (as needed)**
- Watch-folder auto-rebuild.
- Generate a sheet index (CSV, or a PDF page) from the final order.
- Page labels matching sheet numbers (so the PDF viewer's page box shows "S2.1").
- Optional stamp/footer (e.g. "PERMIT SET – 2026-11-13") on consultant sheets.
- Batch: rebuild several recipes at once (e.g. full set + structural-only + civil-only subsets).
- Output compression/optimization.

---

## 9. Decisions & open questions

**Decided (2026-11-13)**

| Topic | Answer | Effect on design |
|---|---|---|
| Primary set source | Revit export with a bookmark per sheet | Bookmark-based sheet anchors are the default; text detection deferred. |
| Placeholder sheets | Not used | `replace` anchor deferred to Phase 4. |
| Consultant files | One PDF per discipline | Each insert is a single file inserted as a block; no folder-of-sheets mode. |
| Signatures | Visual verification only | No digital-signature warning; stamp/signature *appearance* must be preserved (§4 step 4). |
| File storage | Mirrored Google Drive | Relative paths, sync-safe writes, Drive temp/conflict-file handling (§3.3, §4.1a). |
| Master file name | `YYYY_mmdd_{ADDRESS}.pdf` or `{ADDRESS}.pdf` | Primary is matched with `*{ADDRESS}.pdf`, newest wins. |
| Output name | `YYYY_mmdd_{ADDRESS} - COMBINED.pdf` (build date) | Template `"{date:%Y_%m%d}_{address} - COMBINED.pdf"`; outputs are never picked up as inputs. |
| Project name (2026-12-20) | Folders aren't always named after the project (e.g. `…/Sheet Build/`). | Optional top-level `name:`, set in Project settings and written by New project. The window lists projects by `name:`, else `address:`, else the project folder (skipping a `Drawing Set` folder). |
| Moving a recipe (2026-12-20) | The recipe's folder is the project, but it isn't always where the PDFs are. | Project settings' Recipe file can be edited: Save moves the `.dset.yaml` and rewrites relative `file:` and `output:` folders (as `../..` if need be) so they point at the same places; absolute paths stay. Refused if the folder already has a recipe. Writes Build.cmd/Sheets.cmd beside it if missing; the old ones are left, with a note. |
| Check messages in plain words (2026-12-21) | "NO PDF BOOKMARK" and similar meant little without knowing PDF internals. | Statuses are sentence-case constants in sheetindex.py ("Missing from the PDF", "Name differs from the Revit sheet index"…), each with a meaning (MEANING) shown as the status tooltip and listed in the README's Check output messages; a test keeps the three in step. The column headings keep "Revit sheet index" / "PDF bookmark", with tooltips. |
| Shared look: desktop-app-style (2026-12-21) | A second app should look and install the same without re-describing it. | Like report-pdf-style: a skill (UA-Revit/.claude/skills/desktop-app-style) with qt_common.py (theme, widgets, LogView, BusyPanel, StartPage, menus, About, logging and error dialog, start_app) and generic packaging files driven by pyproject's [tool.desktop-app]. Apps keep identical copies; a test compares them with the master (skipped without it). This app's own colours stay in gui/style.py, its details in gui/support.py (AppInfo). |
| Project folder shown (2026-12-21) | Patterns are relative to the folder holding the .dset.yaml, but the window never named that folder, so a file found two folders up (or missed there) was hard to explain. | Input files starts with a Project folder line (path, Open). The Folder column is relative to it, in words: project folder, project folder\\T24, 1 folder up, 2 folders up\\Structural; more than two levels up, or another drive, shows the full path. Full path in the tooltip. |
| Undo and Close project (2026-12-21) | Edits save at once, so a wrong Remove had no way back; no way back to the start page without restarting. | Before each edit the window keeps the project file's bytes (and path); Edit > Undo (Ctrl+Z) writes them back, newest first, up to 30, moving the file back if the edit moved it. The history lives only while the project is open. File > Close project (Ctrl+W) returns to the start page. |
| Menus, About, error reports (2026-12-20) | A bona fide app: features findable with their shortcuts; the AGPL's legal notices shown in the program; failures in the console-less installed app not silent. | File / Build / Help menus (buttons stay; menu items enabled like their buttons). Help > About shows version, author (package metadata, bundled by PyInstaller), the AGPL notice, no-warranty and the source link, plus library versions. `dset/gui/support.py`: rotating log in `%LOCALAPPDATA%\PDF Drawing Set\logs\` (the window's log lines, errors, a `faulthandler` crash.log), and an excepthook that shows a dialog with a copyable report. |
| Sheet index headers (2026-12-20) | Cover sheet lists aren't always headed SHEET NUMBER / SHEET NAME: some say NAME / TITLE (the number under NAME), and some exports write both headings as one line ("NUMBER NAME"). | The number column's header may be NUMBER, SHEET NUMBER, SHEET NO., NO., SHEET or NAME, beside a SHEET NAME / NAME / SHEET TITLE / TITLE / DESCRIPTION header, or both in one line. It counts only if sheet numbers sit under it, so the NAME column of a NUMBER / NAME table is never taken for numbers. |
| A project is its file (2026-12-20) | "Project" was never explained, and it meant a folder: confusing when the recipe isn't beside the PDFs. | The `.dset.yaml` is the project document: Open project… picks the file; the recent list remembers files (folders saved by older versions are read as their recipe). With no project open the window shows a start page that says what a project is, with New project…, Open project… and the recent projects. Project settings calls it "Project file". One recipe per folder still holds (the .cmd helpers find it by folder). |
| Stale-file warnings (2026-12-20) | An old Revit export was used without anything looking wrong. | Each build stores its inputs (path, size, modified time) as JSON in the PDF's docinfo `/DsetSources` (no sidecar file). `dset/freshness.py` compares current inputs with the last build's record (new / unchanged / older), flags files modified in the last 2 minutes, and looks for newer PDFs matching the pattern's file name in the chosen file's folder and the project folder and two folders above each (skipped for patterns like `*.pdf`; builds and conflict copies ignored). The window shows a "Since last build" column, logs warnings after a preview and a build, and sums them up in a red line beside Build (details on hover). Build never asks: a question every build was tiresome. Builds made before this have no record, so status stays blank until the next build. |
| Multiple outputs | Not needed | One output per recipe. |
| Workspace (2026-11-14) | The tool has its own `Projects/<project>/` folders, **separate from the Revit/Drive work folders**. Revit exports and consultant PDFs go in; output goes to `<project>/pdf_out/`; the user then drags it to Google Drive on the web. Copying to another Drive account may come later. | Default output `pdf_out/{date:%Y_%m%d}_{address} - COMBINED.pdf`; `{address}` defaults to the folder name; commands accept a project folder. Drive-sync safeguards (§4.1a) stay but matter less. |
| Old outputs (2026-11-14) | Keep them | `dset purge RECIPE --keep N [--yes]` deletes all but the newest N; dry run unless `--yes`. |

**Learned from the first real project's files (2026-11-13)**

- Revit writes a **page label** per sheet (`"A0.0 - TITLE SHEET…"`), more reliable than bookmarks, which use named destinations and can dangle. Sheet detection order is therefore labels → bookmarks → title-block text. Reading title-block text is slow (about a quarter of a second per sheet), so when labels or bookmarks number most pages, only the pages they leave unnumbered are read, and a number found there is used only if no other page has it (2026-12-20: an 83-sheet Revit export with one unlabelled sheet went from ~21 s to ~0.1 s, with the same results on real projects).
- The Revit set *does* contain consultant sheets: civil was placed in Revit as images of an older set. So `replace` (with a pattern, e.g. `replace: "C-*"`) moved into Phase 1, and Revit's sheet hyperlinks to replaced sheets are re-pointed to the consultant page with the same sheet number.
- Consultant bookmarks can't be trusted (the structural PDF had 261 bookmarks, mostly broken, several pointing to the wrong page). The tool rebuilds the outline from scratch: one bookmark per output page, and page labels to match.
- Sheet anchors accept patterns: `after: "A*"` = after the last A-sheet, so adding sheets doesn't require editing the recipe.
- Python 3.10 is what's installed; the code targets 3.10+.

**Still open**

1. A stamped consultant PDF with *form-field* signatures (not just stamp images in the content) to verify flattening on a real file.
