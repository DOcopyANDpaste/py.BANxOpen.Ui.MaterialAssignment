"""Every module of the tool imports: the NX-free ones as they are, the NX ones under Foundation's NXOpen stand-in. This
is what catches a wrong import name without NX (pyright overlooks NX stub defects in the NX modules, and that hides a
bad import too). The launcher's bootstrap is checked here as well."""

from __future__ import annotations

import importlib
import runpy
import sys
from pathlib import Path

import pytest

from banxopen.foundation.testing import fake_nxopen

NX_FREE = ("pages", "pending", "presenter", "rows", "search", "session", "text")
NX = ("block_ui_generated", "dialog", "entry", "material_display_generated", "property_window", "view")
LAUNCHER = Path(__file__).resolve().parents[1] / "application" / "MaterialAssignment.py"


@pytest.mark.parametrize("module", NX_FREE)
def test_the_nx_free_modules_import_without_nx(module: str):
    importlib.import_module(f"banxopen.ui_material_assignment.{module}")
    assert "NXOpen" not in sys.modules


@pytest.mark.parametrize("module", NX)
def test_the_nx_modules_import(module: str):
    with fake_nxopen():
        importlib.import_module(f"banxopen.ui_material_assignment.{module}")


def test_the_launcher_imports_its_entry_without_running_it():
    """Run as NX imports a journal, but not as `__main__`: the dialog is not launched."""
    with fake_nxopen():
        names = runpy.run_path(str(LAUNCHER), run_name="launcher_under_test")
    assert callable(names["main"]) and callable(names["GetUnloadOption"])


def test_the_launcher_puts_a_deployed_lib_folder_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Deployed: <folder>/application/MaterialAssignment.py and <folder>/lib. The bootstrap runs before any import."""
    (tmp_path / "application").mkdir()
    (tmp_path / "lib").mkdir()
    launcher = tmp_path / "application" / "MaterialAssignment.py"
    launcher.write_text(LAUNCHER.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(sys, "path", list(sys.path))
    with fake_nxopen():
        runpy.run_path(str(launcher), run_name="launcher_under_test")
    assert sys.path[0] == str(tmp_path / "lib")
