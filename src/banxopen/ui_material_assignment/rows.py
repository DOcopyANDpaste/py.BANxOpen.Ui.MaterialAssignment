"""What the dialog's trees, filter dropdowns and context menus show, built from the session as plain values. The view
writes these to the blocks as they are."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from banxopen.foundation import BodyId, BodyInfo
from banxopen.foundation.ui import CHECKED, SEPARATOR, UNCHECKED, MenuItem, TreeRow
from banxopen.materials import (
    Material,
    MaterialCategoryNode,
    MaterialId,
    MaterialPartAttributes,
    MaterialPropertyValue,
    same_text,
)
from banxopen.sheetmetal import SheetMetalMaterialRow, SheetMetalRowFilter, format_thickness
from banxopen.ui_material_assignment.pending import (
    PendingAssignment,
    PendingBodyRow,
    PendingBodyStatus,
    PendingEntry,
    PendingPreferred,
    PendingRemoval,
)
from banxopen.ui_material_assignment.session import AssignmentSession, MaterialPick
from banxopen.ui_material_assignment.text import UiText

Column = tuple[int, str, int]
"""(id, title, width)."""


# ---- Columns ----


class MaterialColumn:
    NAME: Final = 0
    DETAIL: Final = 1
    DENSITY: Final = 2


class AssignmentColumn:
    NAME: Final = 0
    COUNT: Final = 1
    DISPLAY_MATERIAL: Final = 2
    PENDING: Final = 3
    """What a body is about to be changed to."""
    GRADE: Final = 4
    """In the NX Sheet Metal application only."""


class PendingColumn:
    NAME: Final = 0
    KIND: Final = 1
    STATUS: Final = 2


def material_columns(text: UiText) -> tuple[Column, ...]:
    return (
        (MaterialColumn.NAME, text.column_material, 220),
        (MaterialColumn.DETAIL, text.column_description, 160),
        (MaterialColumn.DENSITY, text.column_density, 90),
    )


def assignment_columns(text: UiText, show_grade: bool) -> tuple[Column, ...]:
    columns: tuple[Column, ...] = (
        (AssignmentColumn.NAME, text.column_material_or_body, 220),
        (AssignmentColumn.COUNT, text.column_bodies_or_kind, 110),
        (AssignmentColumn.DISPLAY_MATERIAL, text.column_display_material, 140),
        (AssignmentColumn.PENDING, text.column_pending, 200),
    )
    return (*columns, (AssignmentColumn.GRADE, text.column_sheet_metal_grade, 150)) if show_grade else columns


def pending_columns(text: UiText) -> tuple[Column, ...]:
    return (
        (PendingColumn.NAME, text.column_material_or_body, 220),
        (PendingColumn.KIND, text.column_kind, 90),
        (PendingColumn.STATUS, text.column_status, 260),
    )


# ---- What a row stands for ----


@dataclass(frozen=True, slots=True)
class AssignmentRowRef:
    """A current-assignment row: a material in use (`body` None, `bodies` all of its bodies) or one body under it, so a
    command can act on either alike."""

    material_label: str
    resolved_material_id: MaterialId | None
    bodies: tuple[BodyInfo, ...]
    body: BodyInfo | None
    is_unassigned: bool
    assignment_count: int = 1
    """How many bodies the part says carry the material (bodies only seen by one of the two reads included)."""


@dataclass(frozen=True, slots=True)
class PendingRowRef:
    """A pending row: a whole entry (`row` None), or one body in it. The preferred-material change is an entry with no
    bodies."""

    entry: PendingEntry | PendingPreferred
    row: PendingBodyRow | None

    @property
    def bodies(self) -> tuple[BodyInfo, ...]:
        return tuple(r.body for r in self.entry.rows) if self.row is None else (self.row.body,)


def entry_name(session: AssignmentSession, entry: PendingEntry | PendingPreferred) -> str:
    if isinstance(entry, PendingRemoval):
        return session.text.remove_material_entry
    if isinstance(entry, PendingPreferred):
        return session.text.preferred_entry(entry.material)
    return session.support.label(entry.material.name, entry.row)


# ---- Material tree ----


def material_rows(session: AssignmentSession) -> tuple[TreeRow[MaterialPick], ...]:
    """Categories (not pickable), their materials, and under each material of a sheet metal library the standards file
    rows the filters leave: the Sheet Metal Preferences materials the user actually picks."""
    categories, rows_by_material = session.material_tree()
    # A search opens every level, so each match is in sight.
    expand = not session.search.is_empty
    return tuple(_category(c, rows_by_material, expand) for c in categories)


def _category(
    node: MaterialCategoryNode, by_material: Mapping[str, tuple[SheetMetalMaterialRow, ...]], expand: bool
) -> TreeRow[MaterialPick]:
    children = [_category(c, by_material, expand) for c in node.children]
    for material in node.materials:
        density = density_text(material)
        rows = by_material.get(material.name.casefold(), ())
        children.append(
            TreeRow(
                material.name,
                MaterialPick(material),
                {MaterialColumn.DETAIL: material.description or "", MaterialColumn.DENSITY: density},
                tuple(
                    TreeRow(
                        row.name,
                        MaterialPick(material, row),
                        {MaterialColumn.DETAIL: row.describe(), MaterialColumn.DENSITY: density},
                    )
                    for row in rows
                ),
                expanded=expand,
            )
        )
    return TreeRow(node.display_name, None, children=tuple(children), expanded=expand)


def density_text(material: Material) -> str:
    density = next((p for p in material.properties if "density" in (p.name or "").casefold()), None)
    if density is None:
        return ""
    unit = density.unit or ""
    return density.as_string() if not unit.strip() else f"{density.as_string()} {unit}"


def tooltip(pick: MaterialPick, text: UiText) -> str:
    material = pick.material
    lines = [pick.display_name]
    if pick.row is not None:
        lines += [text.sheet_metal_material_made_of(material.name), pick.row.describe()]
    category = material.category
    lines.append(
        text.category_separator.join(category.path_segments) if category.path_segments else category.display_name
    )
    if material.description and material.description.strip():
        lines.append(material.description)
    return "\n".join(lines)


# ---- Material property window ----


class PropertyColumn:
    NAME: Final = 0
    VALUE: Final = 1
    UNIT: Final = 2


def property_columns(text: UiText) -> tuple[Column, ...]:
    return (
        (PropertyColumn.NAME, text.column_property, 220),
        (PropertyColumn.VALUE, text.column_value, 200),
        (PropertyColumn.UNIT, text.column_unit, 90),
    )


def property_rows(material: Material, text: UiText) -> tuple[TreeRow[MaterialPropertyValue], ...]:
    """The material's class, and its properties under it. MatML properties come in three practical shapes and nothing
    declares which: a single value is one row; a comma-separated list (typically a temperature-dependent table) is a
    row with one child per entry, which is why this is a tree and not a table."""
    rows: list[TreeRow[MaterialPropertyValue]] = []
    for prop in material.properties:
        values = prop.as_array()
        unit = prop.unit or ""
        name = prop.name if not (prop.symbol or "").strip() else f"{prop.name} ({prop.symbol})"
        is_table = len(values) > 1
        rows.append(
            TreeRow(
                name,
                prop,
                {
                    PropertyColumn.VALUE: text.property_values(len(values)) if is_table else prop.as_string(),
                    PropertyColumn.UNIT: unit,
                },
                tuple(TreeRow("", prop, {PropertyColumn.VALUE: v, PropertyColumn.UNIT: unit}) for v in values)
                if is_table
                else (),
            )
        )
    return (TreeRow(material.category.display_name, None, children=tuple(rows)),)


# ---- Current assignment tree ----


def assignment_groups(session: AssignmentSession) -> tuple[AssignmentRowRef, ...]:
    """One group per material name in use (case-insensitive, first spelling met), bodies by name; the part's preferred
    material first, the unassigned group last, the rest by name. The preferred material is a part-level value, so it
    has a group even when no body carries it (no bodies, a count of 0)."""
    text = session.text
    by_id = {b.id: b for b in session.bodies}
    groups: dict[str, tuple[str, list[MaterialId | None], list[BodyId]]] = {}
    for assignment in session.assignments.values():
        label = assignment.material_name if assignment.material_name is not None else text.unassigned
        _, resolved, ids = groups.setdefault(label.casefold(), (label, [], []))
        resolved.append(assignment.resolved_material_id)
        ids.append(assignment.body_id)
    result: list[AssignmentRowRef] = []
    for label, resolved, ids in groups.values():
        resolved_id = next((r for r in resolved if r is not None), None)
        bodies = sorted((by_id[i] for i in ids if i in by_id), key=lambda b: b.name.casefold())
        unassigned = resolved_id is None and label == text.unassigned
        result.append(AssignmentRowRef(label, resolved_id, tuple(bodies), None, unassigned, len(ids)))
    preferred = session.part_preferred
    on_a_body = any(not r.is_unassigned and same_text(r.material_label, preferred) for r in result)
    if preferred is not None and not on_a_body:
        result.append(AssignmentRowRef(preferred, None, (), None, False, 0))

    def key(r: AssignmentRowRef) -> tuple[bool, bool, str]:
        is_preferred = not r.is_unassigned and same_text(r.material_label, preferred)
        return (not is_preferred, r.is_unassigned, r.material_label.casefold())

    return tuple(sorted(result, key=key))


def assignment_rows(session: AssignmentSession) -> tuple[TreeRow[AssignmentRowRef], ...]:
    """The part's real materials, with what the pending list is about to change beside each body. Each material's box
    shows the part's preferred material as it is now; a pending change to it is flagged in the Pending column, on the
    material that becomes preferred and on the one it replaces."""
    text = session.text
    support = session.support
    preference = session.part_preference
    pending = _pending_by_body(session.pending)
    new_preferred = session.pending_preferred
    rows: list[TreeRow[AssignmentRowRef]] = []
    for group in assignment_groups(session):
        count = sum(1 for b in group.bodies if b.id in pending)
        # The part's preferred material on no body: allowed, but not recommended, so always flagged.
        on_no_body = not group.is_unassigned and group.assignment_count == 0
        columns = {AssignmentColumn.COUNT: text.preferred_on_no_body if on_no_body else str(group.assignment_count)}
        flags = [text.group_pending_count(count)] if count else []
        if new_preferred is not None and not group.is_unassigned:
            if same_text(group.material_label, new_preferred):
                flags.append(text.flag_becomes_preferred)
            elif same_text(group.material_label, session.part_preferred):
                flags.append(text.flag_no_longer_preferred)
        if flags:
            columns[AssignmentColumn.PENDING] = text.join_flags(flags)
        if session.show_grade_column:
            columns[AssignmentColumn.GRADE] = support.grade_for_material(group.material_label, preference)
        children: list[TreeRow[AssignmentRowRef]] = []
        for body in group.bodies:
            body_columns = {
                AssignmentColumn.COUNT: body.kind.value,
                AssignmentColumn.DISPLAY_MATERIAL: _display_material(session, body.id),
            }
            claim = pending.get(body.id)
            if claim is not None:
                body_columns[AssignmentColumn.PENDING] = pending_flag(session, *claim)
            if session.show_grade_column:
                body_columns[AssignmentColumn.GRADE] = support.grade_for_body(
                    session.preference_checks.get(body.id), preference
                )
            ref = AssignmentRowRef(group.material_label, group.resolved_material_id, (body,), body, group.is_unassigned)
            children.append(TreeRow(body.name, ref, body_columns))
        state = None
        if not group.is_unassigned:
            state = CHECKED if same_text(group.material_label, session.part_preferred) else UNCHECKED
        rows.append(TreeRow(group.material_label, group, columns, tuple(children), state, warning=on_no_body))
    return tuple(rows)


def _display_material(session: AssignmentSession, body_id: BodyId) -> str:
    assignment = session.assignments.get(body_id)
    display = assignment.current_display_material if assignment is not None else None
    return display.name if display is not None else ""


def _pending_by_body(entries: Sequence[PendingEntry]) -> dict[BodyId, tuple[PendingEntry, PendingBodyRow]]:
    return {row.body.id: (entry, row) for entry in entries for row in entry.rows}


def pending_flag(session: AssignmentSession, entry: PendingEntry, row: PendingBodyRow) -> str:
    text = session.text
    flag = text.flag_remove if isinstance(entry, PendingRemoval) else text.flag_assign(entry_name(session, entry))
    if row.status is PendingBodyStatus.NOT_APPLIED:
        return flag + text.flag_not_applied_suffix
    if isinstance(entry, PendingAssignment) and entry.is_confirmed(row):
        return flag + text.flag_confirmed_suffix
    return flag


def image_of(session: AssignmentSession, row: AssignmentRowRef | None) -> str | None:
    """The thumbnail of the material a current-assignment row names, from the loaded library."""
    if row is None or row.is_unassigned:
        return None
    material = session.material_named(row.material_label)
    return material.image_path if material is not None else None


# ---- Pending tree ----


def pending_rows(session: AssignmentSession) -> tuple[TreeRow[PendingRowRef], ...]:
    """The pending preferred material is checked on the assignment entries of that material, or shown as its own entry
    when none has it; either way it is listed first. Only the display is reordered: Apply keeps the session's order."""
    preferred = session.pending_preferred
    rows: list[TreeRow[PendingRowRef]] = []
    if preferred is not None and not session.preferred_on_entry:
        rows.append(
            TreeRow(
                session.text.preferred_entry(preferred),
                PendingRowRef(PendingPreferred(preferred), None),
                {
                    PendingColumn.KIND: session.text.kind_preferred,
                    PendingColumn.STATUS: session.text.status_preferred(
                        f"{MaterialPartAttributes.CATEGORY} / {MaterialPartAttributes.PREFERRED_MATERIAL}",
                        session.part_preferred,
                    ),
                },
                state=CHECKED,
            )
        )

    def is_preferred(entry: PendingEntry) -> bool:
        return isinstance(entry, PendingAssignment) and same_text(entry.material.name, preferred)

    ordered = sorted(session.pending, key=lambda e: not is_preferred(e))  # stable: the rest keep their order
    for entry in ordered:
        state = None
        if isinstance(entry, PendingAssignment):
            state = CHECKED if is_preferred(entry) else UNCHECKED
        rows.append(
            TreeRow(
                entry_name(session, entry),
                PendingRowRef(entry, None),
                {PendingColumn.KIND: str(len(entry.rows))},
                tuple(
                    TreeRow(
                        row.body.name,
                        PendingRowRef(entry, row),
                        {
                            PendingColumn.KIND: row.body.kind.value,
                            PendingColumn.STATUS: pending_status(session, entry, row),
                        },
                    )
                    for row in entry.rows
                ),
                state,
            )
        )
    return tuple(rows)


def pending_status(session: AssignmentSession, entry: PendingEntry, row: PendingBodyRow) -> str:
    """Blocked and declined bodies are reported when staged and never listed, so a body is either waiting (with a
    rule's warning, or the reassignment the user confirmed) or was left behind by Apply, with why. A pending removal
    names the material it will take off."""
    text = session.text
    if row.status is PendingBodyStatus.NOT_APPLIED:
        return text.status_not_applied(row.message)
    if isinstance(entry, PendingRemoval):
        assignment = session.assignments.get(row.body.id)
        return text.status_pending_removal(assignment.material_name if assignment is not None else None)
    status = text.status_pending_confirmed if entry.is_confirmed(row) else text.status_pending
    return text.status_with_note(status, row.message) if row.message and row.message.strip() else status


# ---- Sheet Metal Preferences filter dropdowns ----


@dataclass(frozen=True, slots=True)
class FilterChoice[T]:
    """One dropdown: "(Any)" then the options. A pick is mapped back through `values`, never parsed from the label,
    which is what lets a thickness be shown rounded and still compare exactly."""

    labels: tuple[str, ...]
    values: tuple[T, ...]
    selected: int
    """0 is "(Any)"."""

    def value_at(self, index: int | None) -> T | None:
        return self.values[index - 1] if index is not None and 0 < index <= len(self.values) else None


@dataclass(frozen=True, slots=True)
class FilterChoices:
    standard: FilterChoice[str]
    physical_material: FilterChoice[str]
    thickness: FilterChoice[float]
    bend_radius: FilterChoice[str]

    def read(
        self, standard: int | None, physical_material: int | None, thickness: int | None, bend_radius: int | None
    ) -> SheetMetalRowFilter:
        """The filter the dropdowns' selected indices stand for."""
        return SheetMetalRowFilter(
            self.standard.value_at(standard),
            self.physical_material.value_at(physical_material),
            self.thickness.value_at(thickness),
            self.bend_radius.value_at(bend_radius),
        )


def filter_choices(session: AssignmentSession) -> FilterChoices:
    """Each dropdown with the options the other filters leave, and the current value selected."""
    f, rows, any_label = session.filter, session.library_rows, session.text.any_filter

    def text_choice(options: tuple[str, ...], current: str | None) -> FilterChoice[str]:
        selected = next((i + 1 for i, o in enumerate(options) if same_text(o, current)), 0)
        return FilterChoice((any_label, *options), options, selected)

    thicknesses = f.thickness_options(rows)
    selected_thickness = next(
        (i + 1 for i, t in enumerate(thicknesses) if f.thickness is not None and t == f.thickness), 0
    )
    return FilterChoices(
        text_choice(f.standard_options(rows), f.standard),
        text_choice(f.physical_material_options(rows), f.physical_material_name),
        FilterChoice((any_label, *(format_thickness(t) for t in thicknesses)), thicknesses, selected_thickness),
        text_choice(f.bend_radius_options(rows), f.bend_radius),
    )


# ---- Context menus ----


class MaterialMenu:
    """Ids in distinct ranges per tree, so a stray id is never mistaken for another tree's command."""

    ASSIGN: Final = 101
    REFRESH: Final = 104
    APPLY_SHEET_METAL_PREFERENCE: Final = 105
    SET_PREFERRED: Final = 106
    """Set as preferred, or Remove as preferred on the preferred material."""


class AssignmentMenu:
    SELECT_BODIES: Final = 201
    REMOVE_MATERIAL: Final = 202
    REFRESH: Final = 203
    ADD_TO_BODY_SELECTION: Final = 204
    SET_PREFERRED: Final = 205


class PendingMenu:
    REMOVE: Final = 301
    CLEAR_ALL: Final = 302
    SET_PREFERRED: Final = 303


def material_menu(session: AssignmentSession, clicked: MaterialPick | None, has_bodies: bool) -> tuple[MenuItem, ...]:
    text = session.text
    if clicked is None:
        return (MenuItem(MaterialMenu.REFRESH, text.menu_refresh),)
    # Assignment needs a target, and the selection block is the only source of one. A sheet metal library assigns its
    # rows, never the bare grade above them.
    assignable = clicked.row is not None or not session.is_sheet_metal_library
    items = [MenuItem(MaterialMenu.ASSIGN, text.menu_add_to_pending, has_bodies and assignable)]
    # Sets the part's preferences straight away. Only a row can be applied, and only on a part with no solid body:
    # once there are bodies, the preferences go with their material.
    if session.is_sheet_metal_library and not session.part_has_solid:
        items.append(
            MenuItem(
                MaterialMenu.APPLY_SHEET_METAL_PREFERENCE,
                text.menu_apply_sheet_metal_preference,
                clicked.row is not None,
            )
        )
    # A row stands for the physical material it is made of: that is what the preferred material names.
    items.append(preferred_item(session, MaterialMenu.SET_PREFERRED, clicked.material.name))
    items += [
        SEPARATOR,
        MenuItem(MaterialMenu.REFRESH, text.menu_refresh),
    ]
    return tuple(items)


def assignment_menu(session: AssignmentSession, clicked: AssignmentRowRef | None) -> tuple[MenuItem, ...]:
    text = session.text
    if clicked is None:
        return (MenuItem(AssignmentMenu.REFRESH, text.menu_refresh),)
    has_solid = any(session.support.is_solid(b) for b in clicked.bodies)
    has_material = any(
        (a := session.assignments.get(b.id)) is not None and a.material_name is not None for b in clicked.bodies
    )
    return (
        MenuItem(AssignmentMenu.SELECT_BODIES, text.menu_select_bodies, bool(clicked.bodies)),
        MenuItem(AssignmentMenu.ADD_TO_BODY_SELECTION, text.menu_add_to_body_selection, has_solid),
        MenuItem(AssignmentMenu.REMOVE_MATERIAL, text.menu_remove_material, has_material),
        preferred_item(
            session, AssignmentMenu.SET_PREFERRED, None if clicked.is_unassigned else clicked.material_label
        ),
        SEPARATOR,
        MenuItem(AssignmentMenu.REFRESH, text.menu_refresh),
    )


def pending_menu(session: AssignmentSession, clicked: PendingRowRef | None) -> tuple[MenuItem, ...]:
    text = session.text
    clear_all = MenuItem(PendingMenu.CLEAR_ALL, text.menu_clear_all_pending, bool(session.pending_count))
    if clicked is None:
        return (clear_all,)
    entry = clicked.entry
    if isinstance(entry, PendingPreferred):
        # On a sheet metal part the change follows the body: it goes when the body's pending change does.
        remove = MenuItem(PendingMenu.REMOVE, text.menu_remove_from_pending, not session.is_sheet_metal_part)
        return (remove, SEPARATOR, clear_all)
    # Nothing is applied from here: Apply/OK apply the whole pending list at once.
    material = entry.material.name if isinstance(entry, PendingAssignment) else None
    return (
        MenuItem(PendingMenu.REMOVE, text.menu_remove_from_pending),
        preferred_item(session, PendingMenu.SET_PREFERRED, material),
        SEPARATOR,
        clear_all,
    )


def preferred_item(session: AssignmentSession, item_id: int, material: str | None) -> MenuItem:
    """Set as preferred; Remove as preferred on the material that already is the preferred one, enabled only when that
    is a pending change. Disabled with no material, and on a sheet metal part, where it follows the body."""
    text = session.text
    if material is None or session.is_sheet_metal_part:
        return MenuItem(item_id, text.menu_set_preferred, False)
    if same_text(material, session.effective_preferred):
        return MenuItem(item_id, text.menu_remove_preferred, session.can_unset_preferred(material))
    return MenuItem(item_id, text.menu_set_preferred)
