# The file NX runs: Alt+F8, the "BA Assign Material..." button (startup\BANxOpen_MaterialAssignment.men), or the
# BANxOpen ribbon tab. No logic: everything is in banxopen.ui_material_assignment.
#
# Deployed, the libraries sit beside this file's folder, and that folder is the user's UGII_USER_DIR:
#     <folder>\application\MaterialAssignment.py
#     <folder>\lib\banxopen\foundation, materials, sheetmetal, ui_material_assignment
# so <folder>\lib goes first on sys.path before anything is imported from it. Run from a repo checkout there is no lib
# folder, and the libraries come from the developer's environment as before.
from __future__ import annotations

import os
import sys
from pathlib import Path


def _library_folder() -> Path:
    """<folder>\\lib: next to this file's own folder; under UGII_USER_DIR should NX run this without `__file__`."""
    try:
        return Path(__file__).resolve().parents[1] / "lib"
    except NameError:
        return Path(os.environ.get("UGII_USER_DIR", "")) / "lib"


_LIB = _library_folder()
if _LIB.is_dir() and str(_LIB) not in sys.path:
    sys.path.insert(0, str(_LIB))

from banxopen.foundation.nx.dev import purge_banxopen_modules

purge_banxopen_modules()  # no-op unless BANXOPEN_DEV=1
from banxopen.ui_material_assignment.entry import GetUnloadOption, main

if __name__ == "__main__":
    main()
