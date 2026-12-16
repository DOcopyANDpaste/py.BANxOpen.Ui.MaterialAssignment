# BANxOpen.Ui.MaterialAssignment (Python)

The NX Block UI dialog that assigns physical materials to bodies, for NX 2606 (Designcenter), whose embedded Python is
CPython 3.12. Every rule, check and message comes from the libraries:
[Materials](https://github.com/DOcopyANDpaste/py.BANxOpen.Materials) (`MaterialAssignmentService`) and
[SheetMetal](https://github.com/DOcopyANDpaste/py.BANxOpen.SheetMetal) (`SheetMetalAssignmentSupport`, `SheetMetalServices`).

## Layout

| File | Role | NX |
|---|---|---|
| `session.py` | The pending list: what is staged, replaced, applied and reported (the decision tree below) | no |
| `rows.py` | What the trees, filter dropdowns and context menus show, as `TreeRow` and `MenuItem` values | no |
| `presenter.py` | Reads the view, calls one session gesture, redraws what it changed | no |
| `text.py` | The dialog's own wording (`UiText`) | no |
| `pages.py` | The order the tab pages' trees are built in: page, then columns, then rows (see Trees) | no |
| `view.py` | Every block ID and block read and write; tree handlers; the NX side of the page sequence | yes |
| `property_window.py` | The material property popup (`MaterialDisplay_UIBlock.dlx`), opened by the **Material Properties...** button (see [NX Open notes](#nx-open-notes)) | yes |
| `dialog.py` | Subclass of the generated dialog: each callback is one delegation | yes |
| `entry.py`, `application/MaterialAssignment.py` | Wiring, and the three-line file NX runs | yes |
| `*_generated.py` | The Styler's output. Never edited | yes |

The NX-free modules are tested without NX (`tests/`), and import-linter keeps NXOpen out of them.

## Assignment logic

The basic rules:

- **Nothing touches the part until Apply / OK.** "Add to pending" and "Remove material" only list the change in the
  **Pending** tab. Until Apply, the **Current Assignment** tab keeps showing what each body really has, and flags the
  pending change in its *Pending* column.
- **One pending change per body.** If you act on the same body again, the latest action replaces the earlier one.
  This applies to assignments and removals alike.
- **Apply is final.** Cancel never reverts what was applied; it only discards what is still pending.

### A. "Add to pending" (material tree, right-click)

```
Add to pending (picked material [+ sheet metal row])
├─ No body selected? ─────────────────────────────► Error "Select at least one body". Pending unchanged.
├─ Selection not in the part any more? ──────────► Error "Refresh and try again". Pending unchanged.
├─ Body ALREADY HAS this material (same physical material; for a sheet metal body with a row picked,
│  the part's Sheet Metal Preferences are also that row)?
│   ├─ Not planned, not staged, no confirmation asked
│   ├─ Reported: "[Body] already has <material>"
│   └─ If the body had a pending change (another assignment, or a removal), it is dropped
│      (assigning what it already has means "leave it as it is")
├─ Every selected body already has it? ─────────► Info "Nothing to add to pending". Nothing staged.
├─ Plan the remaining bodies against the part's REAL current materials
├─ Plain material picked, but a non-blocked sheet metal body is selected?
│                                                 ► Error "pick a sheet metal row". Pending unchanged.
├─ Sheet metal conflict (another sheet metal body, real or pending, has a different material/row;
│  a body pending removal counts as having no material)?
│                                                 ► Error (conflict details). Pending unchanged.
├─ For each body in the plan:
│   ├─ Blocked by a rule ────────────────────────► reported "blocked: <reason>"; NOT staged;
│   │                                               its earlier pending change, if any, is KEPT
│   ├─ Needs confirmation (reassignment, coating, thickness) → one prompt for the entry
│   │   ├─ Yes ──────────────────────────────────► staged; the confirmation is remembered
│   │   └─ No ───────────────────────────────────► reported "skipped: not confirmed"; NOT staged;
│   │                                               its earlier pending change, if any, is KEPT
│   └─ Ok (with or without a warning) ───────────► staged
├─ Nothing staged? ──────────────────────────────► Error "<material> was not added to pending" + reasons.
└─ Something staged:
    ├─ Only the staged bodies are taken out of earlier pending entries (entries left empty are dropped)
    │   A pending removal replaced this way is reported: "[Body] its pending removal was replaced"
    ├─ The new entry (staged bodies only) is added to Pending
    ├─ One info box for anything left out (already has it / blocked / declined), replaced, or warned about
    ├─ Pending tab, Status column:  "Pending"  |  "Pending: <warning>"  |  "Pending — confirmed: <reason>"
    └─ Current Assignment tab: materials unchanged; Pending column flags the change
         body row  → "→ <new material [row]>"   (+ " (confirmed)" when a confirmation was given)
         group row → "<n> pending"   (+ "; → preferred" / "; → no longer preferred" for a pending preferred change)
```

### B. "Remove material" (Current Assignment tab, right-click)

```
Remove material (the clicked rows' bodies)
├─ Body has no material ─────────────────────────► skipped: "[Body] has no material"
├─ Body pending an assignment to Y ─────────────► the assignment is REPLACED by the removal
│                                                   (reported: "[Body] its pending assignment to Y was replaced")
└─ Added to the single "Remove material" entry in Pending (no confirmation; Apply is the confirmation)
     Pending tab:  "Remove material" ▸ Body   Status "Pending — currently <material>"
     Current tab:  Pending column "→ (remove material)"; group row "<n> pending"
```

### C. Apply / OK

```
Apply / OK
├─ Something to apply (pending entries, or a preferred material change)
│   ├─ No preferred material would be defined ──► error "Define a preferred material before saving";
│   │                                              nothing is applied (see F)
│   ├─ Re-read the part
│   ├─ The removal first (each body is in only one entry, so the order is only for predictability):
│   │   ├─ Bodies no longer in the part ──────────► reported and dropped
│   │   ├─ Cleared ────────────────────────────────► leave Pending
│   │   ├─ Partial failure ───────────────────────► bodies that still have a material stay pending
│   │   └─ Failed ─────────────────────────────────► all stay pending ("Not applied — <NX message>")
│   ├─ Then each assignment, in order:
│   │   ├─ Bodies no longer in the part ──────────► reported and dropped
│   │   ├─ Re-plan against the part as it is now
│   │   ├─ Sheet metal conflict now? ─────────────► whole entry stays pending ("Not applied — conflicts …")
│   │   ├─ Bodies that newly need confirmation → prompt (earlier answers are reused)
│   │   ├─ Bodies blocked or declined now ────────► stay pending ("Not applied — blocked: … / not confirmed")
│   │   ├─ Apply the rest to the part
│   │   │   ├─ Ok ─────────────────────────────────► they leave Pending
│   │   │   ├─ Partial failure ───────────────────► bodies that now carry the material leave Pending;
│   │   │   │                                       the rest stay ("Not applied — <NX message>")
│   │   │   └─ Failed ─────────────────────────────► all stay pending ("Not applied — <NX message>")
│   │   └─ Re-read the part (the next entry is planned against what this one did)
│   ├─ Then the preferred material, when it changes, to the part attribute Materials / NX_MaterialPreferred
│   │   ├─ Ok ─────────────────────────────────────► leaves Pending
│   │   └─ Failed ─────────────────────────────────► stays pending, with NX's message
│   ├─ One message: error if anything is still pending, info if everything applied but there were notes
│   └─ Both trees refresh: Current shows the new materials, Pending shows only what is left
│       ├─ Apply: the dialog stays open
│       └─ OK: anything still pending? → the dialog stays open, so you can see what did not apply
│                                     else → closes
├─ Pending empty, sheet metal row picked, bodies selected → Add to pending + apply, as above
├─ Pending empty, sheet metal row picked, no solid body in the part → sets only the Sheet Metal Preferences
└─ Pending empty, nothing picked → Apply: error "Nothing is pending"; OK: closes
```

### D. Other actions

```
Remove from pending / Clear all pending ► removed from the list only; the part is not touched. Clear all also
                 drops the preferred material change
Cancel / close ► anything still pending (the preferred material change included) is discarded, after "N pending
                 change(s) … will be discarded. Close anyway?" when there is any. Applied changes are final and are
                 never reverted.
Refresh        ► re-reads the part and drops pending bodies that no longer exist (Apply re-plans the rest)
```

### E. On open (sheet metal part)

Runs once, on the first show, when the part's Sheet Metal Preferences name a material (Parameter Entry is Material
Table) and a sheet metal library is loaded.

```
On open
├─ Every sheet metal body in sync with the preferences ─► nothing
├─ ONE sheet metal body, and its material differs from the preferences row's (or it has none)
│   ├─ Plan it against the preferences row, with every rule, as "Add to pending" would
│   ├─ Row's material not in the library, or a rule blocks it
│   │                                     ► the body is put in the selection + hint "pick <row> and Apply"
│   └─ Otherwise ► staged in Pending: "<material> [<row>]" for the body
│                   ├─ replacing the body's material counts as confirmed (that is what syncing means)
│                   └─ any other confirmation (row thickness ≠ body thickness) is asked at Apply
├─ Several sheet metal bodies ─► info message only (the multi-body check decides)
└─ Info box: what is out of sync, and what was done about it
   Removing the staged entry from Pending is final for this session of the dialog: it is not staged again.
```

### F. Preferred material

Each part has one preferred material, stored by name in the part attribute **Materials / NX_MaterialPreferred**
(String). Other tools read that attribute. It is written after Apply's pending list, and only when it changes. If the
part has no such attribute yet, it is created in the Materials category.

- **Current Assignment** shows the part's value: its material row has the checked box and is listed first. The tab
  boxes do not change until Apply; a pending change is flagged in the Pending column instead: "→ preferred" on the
  material that becomes preferred, "→ no longer preferred" on the one it replaces (after "<n> pending" when bodies
  are pending too). The preferred material is a part-level value, so it is listed even when no body carries it: a
  row with no bodies, "0 (on no body)" in the Bodies column, drawn in the warning colour.
- **Every change is pending.** *Set as preferred* (right-click in any of the three trees), or a click on a box:
  - a pending assignment of that material already in the list → that entry's box is checked;
  - otherwise → its own entry, "Preferred material: X", which you remove with *Remove from pending*.
  The preferred entry is listed first. Only one change is pending at a time: a new one replaces it. Choosing the
  part's own value drops the change.
- On the material that already is the preferred one, the menu says *Remove as preferred*. For a pending change it drops
  the change, as does a click on its checked box. For the part's own value it is disabled: a part needs a preferred
  material, so you replace it by setting another one.
- **Any material may be preferred**, on a body or not, but on no body is not recommended and always warned about:
  an info message when it is set as preferred, a line in the Apply report, and the warning-coloured row above.
  `AssignmentSettings.warn_preferred_not_in_part` (on by default) switches the two messages off; it is allowed either
  way.
- **Save gate:** Apply/OK refuse while there is something to apply and no preferred material would be defined.
- **Sheet metal part** (one material per part): the preferred material is the sheet metal body's material. It is the
  body's pending assignment if it has one, and otherwise the body's own material when the attribute differs from it.
  *Set as preferred* is disabled. A pending removal from the sheet metal body leaves no preferred material, so Apply
  refuses.

```
Set as preferred <material>
├─ Sheet metal part ──────────────────────► disabled (follows the sheet metal body)
├─ Same as the part's value ──────────────► drops any pending preferred change
├─ Already the pending preferred material ► "Remove as preferred": drops the change
└─ Otherwise ─────────────────────────────► pending preferred = <material>
    ├─ A pending assignment of it? ───────► its entry's box is checked
    ├─ None ──────────────────────────────► "Preferred material: <material>" entry
    └─ On no body ────────────────────────► info note (still staged)
```

## NX Open notes

What NX does that this dialog relies on. Each point is why some code looks the way it does; the code points here
rather than explaining it again.

### Opening a second Block UI dialog

The material property popup is a second Block UI dialog. Two NX facts decide how it is opened:

- **NX Open has no modeless Block UI dialog.** `BlockDialog.Launch()` and `Show()` both return only when the dialog
  closes, and a dialog cannot run on another thread. The popup is therefore modal: it cannot stay open beside the main
  dialog. A side-by-side view would mean embedding the property blocks in the main dialog.
- **Open it only from a button's `update_cb`.** The main dialog has a **Material Properties...** button (`btn_MatProp`).
  Its `update_cb` reaches `presenter.on_update(Block.SHOW_PROPERTIES)`, which launches the popup for the picked
  material. A dialog launched from inside a *tree* callback (double-click or context menu) never hands control back to
  the main dialog after it closes, and NX has to be killed. For this reason the material tree has no double-click
  handler, and its context menu has no Properties item.

The popup (`property_window.py`) is created for each material and disposed when it closes. The Styler generates no
cancel callback, so one is added with `AddCancelHandler` (as in the main dialog). Its `dialogShown_cb` fills the tree
only once, because it can fire again, and inserting a column twice throws.

### Tab-page trees are built lazily

Every tree (Material, Current Assignment, Pending) opens with its top-level rows expanded (level 1), and is expanded
again after each rebuild.

NX builds a tab page's tree control only once the page has been made active. A tab switch reaches `update_cb`
*before* NX builds the page, and with a TabControl, `dialogShown_cb` does not fire again afterwards. Columns and nodes
added to a control that is not built do not take. So the trees are built in one fixed order (`pages.py`):

1. **Page.** On every `dialogShown_cb`, each page whose tree is not built is made active in turn, then the user's page
   comes back. Changing the page fires callbacks, and those do no tree work while this runs (`is_building_pages`).
2. **Columns**, then confirmed with `NumberOfColumns`. A page whose columns did not take is not drawn.
3. **Rows**, the latest ones, parent before child (`TreeBinding.show`).
4. After that, a redraw goes straight to any built page, open or not.
5. At the end of every redraw, `reconcile` gives the columns back to a control NX rebuilt (after Apply, for example) and
   draws any rows still waiting, from the latest ones.

Failures are logged as warnings starting with `pages:` in the syslog (Help > Log File). With `BANXOPEN_DEBUG=1`,
every step is also logged to the Listing Window, so an empty tab shows which step did not happen.

### Tree API details (`TreeBinding`, Foundation)

- A root row is inserted with `NXOpen.BlockStyler.Node.Null` as parent and as "insert after", not `None`: `None`
  raises `TypeError` (as Siemens' TreeListDemo sample shows; the stubs leave `Node.Null` out).
- `CreateNode` on a control that is not built returns `None` rather than raising.
- Nodes are mapped back to values by `Tag`: NX can hand a callback a new wrapper for an existing node.
- Select handlers fire while nodes are deleted during a rebuild, so they check `is_rebuilding`.
- `SetState` does not fire the state-change handler; a click on the state icon does. The preferred-material boxes are
  state icons, because the tree has no checkbox control.
- A context menu is disposed only after `SetMenu`, which takes its copy.
- Cancelling a sketch drawn on the fly in the same dialog can empty a tree behind its binding (`is_stale`), so it is
  shown again.

### Exceptions at callback boundaries

An exception that escapes an NX callback leaves a dialog that has silently stopped responding. Dialog callbacks are
wrapped with `ui_callback`, and tree handlers with `guarded_handler` (both in Foundation). Each logs the error, writes
its traceback to the Listing Window, and tells the user.

### Labels and bitmaps

A label's `Bitmap` is set only to an existing full BMP path (`existing_bitmap`): NX reports a missing file in a
message box of its own, not as an exception.

### Stub gaps

The `# pyright:` lines at the top of NX-facing modules turn off rules that only report defects in the NX stubs:
instance methods declared without `self`, enum members typed as `int`, and collections without `__iter__`. The
dev machine's stubs are NX 2412's. The generated dialog base classes are untyped, so pyright infers their attributes
as `None`.

## Changing messages

Text lives with whatever produces it. The dialog shows a library's message as-is and never rewords it.

| To change... | Edit |
|---|---|
| A rule outcome, a per-body apply reason ("blocked: ...", "not confirmed", "no longer in the work part", NX's refusal), the confirmation question | `MaterialsText` (BANxOpen.Materials) |
| The sheet metal conflict, the Sheet Metal Preferences messages, the open-time sync hint, "set only the preferences?", the SheetMetal Grade column, `material [row]` names | `SheetMetalText` (BANxOpen.SheetMetal) |
| Message box titles, "could not start", the unexpected-error message | `NxDialogText` (BANxOpen.Foundation) |
| Menus, columns, Pending statuses, staging and apply summaries, this dialog's errors and prompts | [`text.py`](src/banxopen/ui_material_assignment/text.py) (`UiText`) |

Keep the `{...}` values. A describer's members can be overridden in a subclass passed to `MaterialEngine.create`,
`SheetMetalServices.create` or `AssignmentSession`.

## Deploying for testing: one custom directory, its settings and its standards

Download the four repos as zips and unpack them side by side. The `<repo>-main` folder names GitHub gives are fine,
and no git history is needed. Then run the build with Python 3.12, or double-click it:

```powershell
py -3.12 scripts\build_test_folder.py --settings-from "<Settings folder>" --config-from "<standards root>"
```

It asks for the output folder; Enter keeps `DEFAULT_OUT`, set near the top of the script. It waits for Enter before
the window closes. It creates `<output folder>\BANxOpen-MaterialAssignment-<date>-<time>\`:

| Folder / file | Holds |
|---|---|
| `application\` | `MaterialAssignment.py` (the launcher), the two `.dlx` files, `_attachments\MaterialAssignment.bmp` |
| `startup\` | `BANxOpen_MaterialAssignment.men` (the "BA Assign Material..." button in the Materials menu), `rbn_banxopen.rtb` + `rbn_banxopen_materials.grb` (the BANxOpen ribbon tab) |
| `lib\banxopen\` | `foundation`, `materials`, `sheetmetal`, `ui_material_assignment`, copied from each repo's `src` |
| `settings\<module>\` | config files, copied from `--settings-from`; they go into `%UGII_SITE_DIR%\Settings\` |
| `standards\<module>\` | standard files, copied from `--config-from`; `STANDARDS_DIR` points here |
| `deploy_local.bat` | copies everything in the folder into the folder set at its top (`TARGET`); add your `config\custom_dirs.dat` before zipping |
| `INSTALL.txt` | the steps (also printed by the build) |
| `VERSION.txt` | each package's version and the folder it was built from |

It writes no `custom_dirs.dat` and sets no environment variables. You add the folder to your own `custom_dirs.dat` and
set `STANDARDS_DIR` in your NX launch `.bat`.

- **The build checks itself.** It finds each repo folder by name, with or without the zip's `-<branch>` suffix, and
  stops if one is missing or there are two. It then imports every module from the built `lib` alone (NXOpen stood in
  for), so a missing file fails the build. It warns when the icon is missing. The
  variables and folder names are read from the built Foundation's `standards.json`, so they match what the code reads,
  and it warns when a required config file is missing.
- **Code is loaded through `custom_dirs.dat`.** NX finds the `.dlx` files in `application\` and reads `startup\` at
  start-up for every folder listed there. The launcher puts `<folder>\lib` first on `sys.path`, so no
  `UGII_PYTHONPATH` or path edit is needed. `UGII_USER_DIR` is not used, so the tester's personal NX settings still
  apply.
- **Two locations, each read through NX** (`Session.GetEnvironmentVariableValue`), with a folder per module:
  - **settings** (config files) in `%UGII_SITE_DIR%\Settings\`: `MATERIAL\material-library-rules.json` (required),
    `SHEETMETAL\sheetmetal-settings.json` (required) and `bead-settings.json` (optional). `UGII_SITE_DIR` is the
    site's own; copy `settings\*` into it by hand.
  - **standards** (standard files) in `%STANDARDS_DIR%\`: `MATERIAL\` the material libraries (`*.xml`),
    `SHEETMETAL\` the sheet metal standards file and bead workbooks.

  The variables and folder names are configured in Foundation's `standards.json`, and a module's folder may be named
  differently in each location. There is no fallback: an unset variable or a missing required file stops the tool
  with a message naming it. The syslog names the folders used and the folder the code was loaded from.
- **A real install** lists each tool folder in the site's `custom_dirs.dat`; `deploy\custom_dirs.dat.example` is a
  template, with the variable lines to add to the NX start script.
- **To verify in NX** on the first test: that the menu button's `ACTIONS` runs the `.py` launcher, whether the ribbon
  tab appears by itself or has to be added once (Customize), that `#` comment lines in `custom_dirs.dat` are ignored,
  and what NX returns for `STANDARDS_DIR` and `UGII_SITE_DIR` (the syslog's `[verify]` lines). Alt+F8 → `MaterialAssignment.py` always works.

## Running from the repos (development)

1. Put the repos' `src` folders on `UGII_PYTHONPATH`, list this repo's folder in `custom_dirs.dat` (so NX finds
   `application\` and `startup\`), set `STANDARDS_DIR` to your standards root, and put the config files in `%UGII_SITE_DIR%\Settings\`. With no
   `lib` folder beside `application\`, the launcher leaves `sys.path` alone.
2. Alt+F8, `application\MaterialAssignment.py`. With `BANXOPEN_DEV=1` the packages are reloaded on every run.

The two `*_generated.py` files were written by hand, not generated. Regenerate each from its `.dlx` with the
Styler's Python language, rename it, and overwrite it; nothing else should need to change.

### Smoke checklist

1. The dialog opens from Alt+F8. All three tabs show their columns and rows the first time each is opened, without
   an error, and SheetMetal Grade in the Sheet Metal application. Apply, then switch tabs: still filled.
2. Select bodies, right-click a material > Add to pending. The Pending tab and the Current tab's Pending column show it;
   the part is unchanged.
3. Apply. The materials change, and **one** Ctrl+Z takes the whole Apply back.
4. A reassignment asks. Yes and No both behave as in the decision tree.
5. A sheet metal library: the filters narrow the rows, a plain material on a sheet metal body is refused, and a second
   sheet metal material is a conflict.
6. A part with one out-of-sync sheet metal body shows the open message and stages the sync.
7. Properties opens the popup, and closing it returns to the dialog.
8. Cancel with something pending asks first. After closing, the syslog (Help > Log File) has no errors and no `pages:`
   warnings.
9. Preferred material, on a part with no NX_MaterialPreferred attribute:
   - stage an assignment and Apply → refused until a material is set as preferred;
   - Set as preferred on a material no body has → its own pending entry; Apply writes it (File > Properties >
     Attributes, Materials category). Ctrl+Z takes back the attribute change on its own ("Set Preferred Material");
   - reopen → the Current tab lists that material first with its box checked;
   - on a sheet metal part, the attribute follows the sheet metal body's material.

## Development

```powershell
python -m venv .venv                       # with Python 3.12: the version NX 2606 embeds (the template's .venv works)
.venv\Scripts\python -m pip install -e ..\BANxOpen.Foundation   # sibling repos first, in dependency order: pip does not read [tool.uv.sources]
.venv\Scripts\python -m pip install -e ..\BANxOpen.Materials
.venv\Scripts\python -m pip install -e ..\BANxOpen.SheetMetal
.venv\Scripts\python -m pip install -e ".[dev]"
New-Item -ItemType Junction -Path .\typings -Target "$env:UGII_BASE_DIR\UGOPEN\pythonStubs"

.venv\Scripts\ruff check . ; .venv\Scripts\pyright ; .venv\Scripts\lint-imports ; .venv\Scripts\python -m pytest --cov
```
