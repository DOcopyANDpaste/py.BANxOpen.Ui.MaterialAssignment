# Changelog

## [1.0.0] - Unreleased (first release to users)

The first release of the Material Assignment tool to users. From here on, versions follow semantic versioning.

### Added in this release
- **One-folder deployment.** `scripts/build_test_folder.py` builds an NX custom directory: the launcher, the dialogs, the menu and ribbon files, the four packages in `lib\banxopen\`, the config files in `settings\` (`--settings-from`, for `%UGII_SITE_DIR%\Settings`), the standard files in `standards\` (`--config-from`, for `STANDARDS_DIR`), `INSTALL.txt` and `VERSION.txt`. The folder names come from Foundation's `standards.json`. It builds from zip downloads: no git history is needed, and `<repo>-<branch>` folder names are accepted. It asks for the output folder (Enter keeps `DEFAULT_OUT`) and waits for Enter before closing. It writes no `custom_dirs.dat` and sets no environment variables; those stay in the NX launch `.bat`. It import-checks the built `lib` on its own. `deploy/` holds the templates for a real install: `custom_dirs.dat.example`, `banxopen_env.bat` (the folder settings), `deploy_local.bat`. The build copies it into the build folder; unzipped, it copies everything in its folder (`application\`, `startup\`, `lib\`, your `config\custom_dirs.dat`, whatever else is in the zip) into the `TARGET` set at its top, and sets no environment variables. Both make plain files and folders, with no access restrictions of their own; everything takes its permissions from the folder it lands in. The build copies file contents only, because `shutil.copy2` on Windows carries the read-only attribute and the "downloaded from the internet" mark. The deploy clears both on the unzipped files before copying. The build also leaves no `__pycache__`, and warns when run as administrator, since what it creates would then be owned by Administrators. Each `lib\banxopen\<package>` is mirrored, so removed modules don't linger, and it pauses before closing. and `launch_nx_lines.bat` (the lines for the NX launch script).
- **The launcher finds its libraries** (`application/MaterialAssignment.py`): `<folder>\lib`, beside the `application\` folder NX loads through `custom_dirs.dat`, goes first on `sys.path`, replacing hand-edited `sys.path` lines in deployed copies. Run without `__file__` it stops with a message instead of guessing. From a repo checkout it changes nothing.
- **Menu and ribbon:** `startup/BANxOpen_MaterialAssignment.men` adds "BA Assign Material..." to the Materials menu, as the C# tool did, running the Python launcher. `startup/rbn_banxopen.rtb` and `rbn_banxopen_materials.grb` add a BANxOpen ribbon tab with the same button.
- **Load location logged:** the syslog says which folder the tool was loaded from.
- **Bigger dialogs on open:** each tree gets an opening size (`view.TREE_SIZE`, 720 x 480; the property window's `TREE_SIZE`, 560 x 420), set in `initialize_cb`, so both windows open larger. They still resize.
- **The property window is titled** "Material Property: {material name}" (`UiText.property_window_title`).
- **Descriptions** of materials from NX's own libraries now show in the material tree and its search, through the Materials parser fix. A sheet metal row's description (its grade) is unchanged.
- `tests/test_imports.py`: every module imports (NX ones under Foundation's `fake_nxopen`), and the launcher's bootstrap is tested.
- **Depends on** `banxopen-foundation>=1.0,<2`, `banxopen-materials>=1.0,<2`, `banxopen-sheetmetal>=1.0,<2`. Those releases carry the requirement fix (`CreateRequirementBuilder` with `Requirement.Null`), without which every requirement write failed in NX 2606.


### Added
- Live search in the material tree (`txt_MatSearch`, NX 2412+ `SetKeystrokeCallbackHandler`). Case-insensitive; every word must appear, in any order. It searches material name and description and, in a sheet metal library, each row's name and description plus its grade's. Only matching materials and rows are shown, categories without a match are dropped, and every level is expanded. It narrows what the Sheet Metal Preferences filters leave and outlives Clear Selections and library changes. Matching lives in `search.py` (NX-free).

### Changed
- In a sheet metal library, a grade (for example `7075-T6`) can no longer be added to pending: "Add to pending" is greyed out on it and stays enabled on its rows. `stage` refuses a grade too (`UiText.pick_sheet_metal_option`). A material with no rows is therefore assignable only from its ordinary library.
- Faster on parts with many bodies. Each gesture reads the part once (`MaterialAssignmentService.rescan` at its start), and Apply re-reads it once after each entry. Before, every plan and apply call rescanned the part twice and measured each solid's volume, roughly 7 scans per entry. Sheet metal thicknesses are read in one pass (`SheetMetalServices.body_thicknesses`). A test (`test_each_gesture_scans_the_part_once...`) keeps it that way.
- Tree handler errors go through Foundation's `guarded_handler`, so their traceback reaches the Listing Window too. The property window reports NX's actual error, not only the .dlx hint.
- The tab-page build steps log at debug (`BANXOPEN_DEBUG=1`); only failures are warnings. The NX-specific reasoning moved from code comments to the README's "NX Open notes".

### Fixed
- The Current Assignment and Pending tabs no longer fail or stay empty when opened. NX builds a tab page's tree only
  once the page has been made active, after the tab-switch `update_cb` returns, so the columns and rows sent from
  that callback never took and were never sent again. The trees are now built in a fixed order (README, NX Open notes):
  every page is built at dialog show, then its columns, then its rows. Each later callback restores what NX rebuilt.
  `pages.py` (`PageSequencer`) holds the order and is tested without NX.
- The material property window no longer leaves NX stuck. It was launched from inside a material tree callback
  (double-click, right-click > Properties), and once it closed the main dialog never got control back, so NX had to
  be killed. It now opens only from the new **Material Properties...** button (`btn_MatProp`), enabled while a
  material is selected. Double-click and the menu's Properties item are gone. `MaterialDisplay_UIBlock.dlx` is now a
  normal dialog (it was a User Defined UI Block, which is meant to be embedded, not launched), with a Cancel handler
  that always closes it.
- No more "unable to load bitmap". `MaterialDisplay_UIBlock.dlx` pointed its label at a BMP on the original author's
  machine, and a material without its own BMP pointed at `default.bmp` whether or not it existed. Labels are now given
  only bitmaps that exist (Foundation `existing_bitmap`); a missing one is logged as a warning.
- The part's preferred material is shown in Current Assignment even when no body carries it. It is a part-level value,
  but the tab only listed materials on a body, so a preferred material on no body was not shown at all. It now has its
  own first row, checked, with "0 (on no body)" in warning colour.
- A pending preferred-material change is flagged in Current Assignment's Pending column: "→ preferred" on the
  material that becomes preferred, "→ no longer preferred" on the one it replaces. The boxes still show the part as it
  is until Apply.
- A preferred material on no body is warned about by default (`AssignmentSettings.warn_preferred_not_in_part` now
  defaults to `True`): an info message when it is set as preferred, and a line in the Apply report.

### Added
- Preferred material (README.md, section F): *Set as preferred* / *Remove as preferred* in the three trees' menus, a box
  on each material row of the Current Assignment and Pending trees, a "Preferred material: X" pending entry, and the
  save gate (Apply/OK need a preferred material). Apply writes the part attribute `Materials / NX_MaterialPreferred`. On
  a sheet metal part it follows the sheet metal body's material.
- `AssignmentSettings(warn_preferred_not_in_part=False)`, the new optional `settings` argument of `AssignmentSession`.
- Needs the BANxOpen.Materials preferred-material API (`MaterialAssignmentService.preferred_material` /
  `set_preferred_material`), from its Unreleased section.

### Changed
- The main dialog is `BlockUI_MatAssignment.dlx` (was `BlockUI.dlx`), regenerated by the Styler; `block_ui_generated.py`
  and `material_display_generated.py` are now real Styler output rather than hand transcriptions.
- Needs BANxOpen.Foundation `existing_bitmap` and the BANxOpen.Materials `image_path` fix, from their Unreleased
  sections.
- **Breaking:** targets NX 2606 (Designcenter) and its embedded CPython 3.12. `requires-python` is now `==3.12.*` (was `==3.11.*`), and the code uses 3.12+ syntax (type-parameter generics such as `class OperationResult[T]`), so it no longer runs on NX 2412's Python 3.11.
- Every module starts with `from __future__ import annotations`, enforced by ruff (`required-imports`). Python 3.12 evaluates annotations as soon as the code is run, so a class naming itself in an annotation, or a name imported only under `TYPE_CHECKING`, raised `NameError` on import (for example `from banxopen.foundation.nx import NxSessionContext`). Multi-exception `except` clauses are parenthesised again (`except A, B:` needs Python 3.14).

## Pre-release history

Development versions before the first release to users; kept for reference.

### Pre-release 1.0.0 - 2026-10-28

#### Added
- Python port of C# BANxOpen.Ui.MaterialAssignment for NX 2412 (CPython 3.11).
- Needs BANxOpen.Foundation 1.1.0 (ui-kit trees and menus) and BANxOpen.SheetMetal 1.1.0
  (`set_preferences` holds its own undo mark).
