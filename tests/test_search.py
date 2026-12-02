"""The material tree's search: the matching rule, then what the session lists and the presenter draws."""

from __future__ import annotations

import dataclasses

from banxopen.foundation import BodyKind
from banxopen.sheetmetal import SheetMetalRowFilter
from banxopen.ui_material_assignment.presenter import Block
from banxopen.ui_material_assignment.rows import MaterialMenu, material_menu, material_rows
from banxopen.ui_material_assignment.search import MaterialSearch
from banxopen.ui_material_assignment.session import MaterialPick, Section
from test_presenter import presenter
from test_session import AL2024, AL6061, ALU, R2024, R2024_THICK, R6061, STEEL, opened, plain_world, sheet_metal_world

from builders import body

STAINLESS = dataclasses.replace(STEEL, description="Stainless, annealed")


def names(rows):
    """Every node's text, depth first."""
    return [n for r in rows for n in (r.text, *names(r.children))]


def listed(session):
    categories, rows_by_material = session.material_tree()
    materials = [m.name for c in categories for m in c.materials]
    return materials, {k: [r.name for r in v] for k, v in rows_by_material.items()}


# ---- Matching ----


def test_an_empty_search_matches_everything():
    search = MaterialSearch.parse("   ")
    assert search.is_empty
    assert search.matches_material(STEEL)
    assert search.matches_row(AL2024, R2024)


def test_matching_ignores_case_and_needs_every_word_in_any_order():
    assert MaterialSearch.parse("STEEL").matches_material(STEEL)
    assert MaterialSearch.parse("0.032 2024").matches_row(AL2024, R2024)
    assert not MaterialSearch.parse("2024 0.063").matches_row(AL2024, R2024)


def test_the_description_is_searched():
    assert MaterialSearch.parse("annealed").matches_material(STAINLESS)
    assert MaterialSearch.parse("baps").matches_row(AL2024, R2024)  # in the row's description (its standard)


def test_a_row_matches_on_its_grades_name():
    assert MaterialSearch.parse("2024-o").matches_row(AL2024, R2024_THICK)


# ---- What the session lists ----


def test_a_plain_library_keeps_only_the_matching_materials():
    s = opened(plain_world(body("b1")))

    s.set_search("alu")

    assert listed(s) == (["Aluminium"], {})


def test_nothing_matching_leaves_an_empty_tree():
    s = opened(plain_world(body("b1")))

    s.set_search("titanium")

    assert material_rows(s) == ()


def test_a_sheet_metal_library_keeps_the_matching_rows_and_their_grades():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))

    s.set_search("0.063")

    assert listed(s) == (["2024-O"], {"2024-o": [R2024_THICK.name]})


def test_a_grades_name_keeps_all_its_rows():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))

    s.set_search("2024")

    assert listed(s) == (["2024-O"], {"2024-o": [R2024.name, R2024_THICK.name]})


def test_the_search_narrows_what_the_filters_leave():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))
    s.set_filter(SheetMetalRowFilter(thickness=0.032))

    s.set_search("6061")

    assert listed(s) == (["6061-T6"], {"6061-t6": [R6061.name]})


def test_the_search_outlives_clearing_the_filters():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))
    s.set_search("6061")

    s.clear_filter()

    assert listed(s)[0] == ["6061-T6"]


def test_a_new_search_redraws_only_the_tree_and_drops_the_pick():
    s = opened(plain_world(body("b1")))
    s.pick(MaterialPick(STEEL))

    s.set_search("steel")

    assert s.take_changes() == {Section.MATERIALS}
    assert s.selected_pick is None


def test_the_same_words_again_change_nothing():
    s = opened(plain_world(body("b1")))
    s.set_search("steel")
    s.take_changes()

    s.set_search("  STEEL ")

    assert s.take_changes() == set()


# ---- Drawing ----


def test_a_search_expands_every_level_and_an_empty_one_does_not():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))

    [category] = material_rows(s)
    assert not category.expanded

    s.set_search("2024")
    [category] = material_rows(s)
    assert category.expanded and all(m.expanded for m in category.children)
    assert names([category]) == ["Alloys", "2024-O", R2024.name, R2024_THICK.name]


def test_each_keystroke_redraws_the_material_tree():
    w = plain_world(body("b1"))
    p, view = presenter(w)
    p.on_shown()

    p.on_search("alu")

    assert names(view.trees["materials"]) == ["Alloys", "Aluminium"]
    assert view.calls[-1] == "reconcile"


def test_committing_the_search_box_reads_its_value():
    w = plain_world(body("b1"))
    p, view = presenter(w)
    p.on_shown()
    view.search = "steel"

    p.on_update(Block.SEARCH)

    assert names(view.trees["materials"]) == ["Alloys", "Steel"]


# ---- Sheet metal grades ----


def test_a_sheet_metal_grade_cannot_be_added_to_pending_but_its_rows_can():
    s = opened(sheet_metal_world(body("sm", BodyKind.SHEET_METAL)))

    def assign(pick):
        return next(i for i in material_menu(s, pick, True) if i.id == MaterialMenu.ASSIGN)

    assert not assign(MaterialPick(AL6061)).enabled
    assert assign(MaterialPick(AL2024, R2024)).enabled


def test_an_ordinary_librarys_material_can_still_be_added_to_pending():
    s = opened(plain_world(body("b1")))

    assert next(i for i in material_menu(s, MaterialPick(ALU), True) if i.id == MaterialMenu.ASSIGN).enabled
