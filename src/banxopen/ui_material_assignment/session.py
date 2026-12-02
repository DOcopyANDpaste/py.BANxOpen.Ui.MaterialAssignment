"""The dialog's state and gestures (the pending list), NX-free. Decision tree: README.md, Assignment logic."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from banxopen.foundation import BodyId, BodyInfo, BodyKind, OperationResult
from banxopen.materials import (
    AssignmentReport,
    BodyMaterialAssignment,
    Material,
    MaterialAssignmentService,
    MaterialCategoryNode,
    MaterialLibrary,
    MaterialLibraryId,
    MaterialLibraryReference,
    MaterialsCodes,
    MaterialsText,
    OutcomeStatus,
    same_text,
)
from banxopen.sheetmetal import (
    NO_FILTER,
    BodyCheck,
    SheetMetalAssignmentSupport,
    SheetMetalMaterialRow,
    SheetMetalPartPreference,
    SheetMetalPreferenceCheckResult,
    SheetMetalPreferenceStatus,
    SheetMetalRowFilter,
    SheetMetalStandardSelection,
    SheetMetalText,
    SyncAction,
    thickness_matches,
)
from banxopen.ui_material_assignment.pending import (
    PendingAssignment,
    PendingBodyRow,
    PendingBodyStatus,
    PendingEntry,
    PendingPreferred,
    PendingRemoval,
    claims_by_body,
    for_sheet_metal,
    removal_of,
    without_bodies,
)
from banxopen.ui_material_assignment.search import NO_SEARCH, MaterialSearch
from banxopen.ui_material_assignment.text import UiText

_log = logging.getLogger(__name__)


class Dialogs(Protocol):
    """How the session talks to the user. `NxMessenger` is one."""

    def show_result(self, result: OperationResult[Any], success_message: str | None = None) -> None: ...
    def ask(self, question: str) -> bool: ...
    def show_error(self, message: str) -> None: ...
    def show_info(self, title: str, message: str) -> None: ...


class SheetMetalPort(Protocol):
    """What the dialog uses of `banxopen.sheetmetal.nx.SheetMetalServices`."""

    @property
    def standard_selection(self) -> SheetMetalStandardSelection: ...
    def read_part_preference(self) -> SheetMetalPartPreference | None: ...
    def body_thicknesses(self, body_ids: Iterable[BodyId]) -> Mapping[BodyId, float | None]: ...
    def set_preferences(self, row: SheetMetalMaterialRow) -> OperationResult[str]: ...


@dataclass(frozen=True, slots=True)
class AssignmentServices:
    materials: MaterialAssignmentService
    sheet_metal: SheetMetalPort
    support: SheetMetalAssignmentSupport
    is_sheet_metal_application: bool
    materials_text: MaterialsText = field(default_factory=lambda: MaterialsText.DEFAULT)
    sheet_metal_text: SheetMetalText = field(default_factory=lambda: SheetMetalText.DEFAULT)


@dataclass(frozen=True, slots=True)
class AssignmentSettings:
    """The dialog's switchable policies."""

    warn_preferred_not_in_part: bool = True
    """Warn when the preferred material is on no body after Apply (when set, and in the Apply report)."""


@dataclass(frozen=True, slots=True)
class MaterialPick:
    """A material tree row: a physical material, or one of its sheet metal standards rows (with the material it is
    made of, which is what bodies are assigned)."""

    material: Material
    row: SheetMetalMaterialRow | None = None

    @property
    def display_name(self) -> str:
        return self.row.name if self.row is not None else self.material.name


class Section(Enum):
    """What a gesture changed, so the dialog redraws only that (a rebuilt tree loses its selection)."""

    LIBRARIES = "libraries"
    FILTERS = "filters"
    MATERIALS = "materials"
    ASSIGNMENTS = "assignments"
    PENDING = "pending"


class AssignmentSession:
    """One dialog session. Each gesture talks to the user through `Dialogs`, records what it changed
    (`take_changes`), and reads the part once (`rescan` at its start)."""

    def __init__(
        self,
        services: AssignmentServices,
        dialogs: Dialogs,
        text: UiText | None = None,
        settings: AssignmentSettings | None = None,
    ) -> None:
        self._materials = services.materials
        self._sheet_metal = services.sheet_metal
        self._support = services.support
        self._is_sheet_metal_application = services.is_sheet_metal_application
        self._materials_text = services.materials_text
        self._sheet_metal_text = services.sheet_metal_text
        self._dialogs = dialogs
        self.text = text or UiText.DEFAULT
        self.settings = settings or AssignmentSettings()
        self.support = services.support
        self.show_grade_column = services.is_sheet_metal_application

        self.libraries: tuple[MaterialLibraryReference, ...] = ()
        self.current_reference: MaterialLibraryReference | None = None
        self.library: MaterialLibrary | None = None
        self.selected_pick: MaterialPick | None = None
        self.search: MaterialSearch = NO_SEARCH
        """The search box's words. Kept across libraries, refreshes and Clear Selections (which clears the filters)."""

        # Sheet metal library only: its standards rows, the user's filters, and the rows they leave.
        self.is_sheet_metal_library = False
        self.library_rows: tuple[SheetMetalMaterialRow, ...] = ()
        self.filter: SheetMetalRowFilter = NO_FILTER
        self.filtered_rows: tuple[SheetMetalMaterialRow, ...] = ()

        self.bodies: tuple[BodyInfo, ...] = ()
        self.assignments: dict[BodyId, BodyMaterialAssignment] = {}
        self.part_preference: SheetMetalPartPreference | None = None
        """Re-read with the bodies. None outside sheet metal parts."""
        self.preference_checks: dict[BodyId, SheetMetalPreferenceCheckResult] = {}
        """How each sheet metal body stands against `part_preference`."""

        self.pending: list[PendingEntry] = []
        """At most one PendingRemoval (first), any number of PendingAssignment; each body in at most one entry."""

        self.part_preferred: str | None = None
        """The part's preferred-material attribute, re-read with the bodies. What the current-assignment tree checks:
        it never changes before Apply."""
        self._staged_preferred: str | None = None
        """The preferred-material change the user staged. Unused on a sheet metal part, where it follows the body."""

        self._filter_seeded = False
        self._initial_sync_checked = False
        self._changes: set[Section] = set()

    # ---- What changed ----

    def take_changes(self) -> set[Section]:
        changes, self._changes = self._changes, set()
        return changes

    def _changed(self, *sections: Section) -> None:
        self._changes.update(sections)

    # ---- Lifecycle ----

    def show(self) -> None:
        """May fire again (tab switch): the library and filters in use are kept."""
        self._materials.rescan()
        self.libraries = tuple(self._materials.list_libraries())
        self._changed(Section.LIBRARIES)
        self._refresh_body_state()
        if self.libraries:
            current = self.current_reference
            keep = current is not None and any(r.id == current.id for r in self.libraries)
            self.select_library(current.id if keep and current is not None else self.libraries[0].id)

    @property
    def selected_library_index(self) -> int | None:
        current = self.current_reference
        if current is None:
            return None
        return next((i for i, r in enumerate(self.libraries) if r.id == current.id), None)

    def apply(self, selected_ids: Sequence[BodyId]) -> bool:
        """Applies the pending list, or with none, a picked sheet metal material. False: not done."""
        if self.has_changes:
            if not self._preferred_ready():
                return False
            self._commit()
            return True
        pick = self.picked_sheet_metal_material()
        if pick is not None:
            return self._apply_picked(pick, selected_ids)
        self._dialogs.show_error(self.text.nothing_pending(self.is_sheet_metal_library))
        return False

    def ok(self, selected_ids: Sequence[BodyId]) -> bool:
        """True lets the dialog close; anything left pending keeps it open (README: C. Apply / OK)."""
        if self.has_changes:
            return self._preferred_ready() and self._commit()
        pick = self.picked_sheet_metal_material()
        if pick is not None and (selected_ids or not self.part_has_solid):
            return self._apply_picked(pick, selected_ids)
        return True

    def cancel(self) -> bool:
        """True lets the dialog close. Pending changes are discarded after a warning; nothing applied is reverted."""
        count = self.pending_count
        if count and not self._dialogs.ask(self.text.discard_pending(count)):
            return False
        self.pending.clear()
        self._staged_preferred = None
        return True

    def refresh(self) -> None:
        """Re-reads the part. Pending entries only lose bodies that are gone; Apply re-plans the rest."""
        self._materials.rescan()
        self._reload()

    def _reload(self) -> None:
        self._refresh_body_state()
        present = {b.id for b in self.bodies}
        gone = [i for e in self.pending for i in e.body_ids if i not in present]
        self.pending = without_bodies(self.pending, set(gone))
        self._changed(Section.PENDING, Section.ASSIGNMENTS)

    # ---- Library and material browsing ----

    def select_library(self, library_id: MaterialLibraryId | None) -> None:
        reference = next((r for r in self.libraries if r.id == library_id), None)
        if reference is None:
            return
        self.current_reference = reference
        self.library = self._materials.load_library(reference)
        self.assignments = self._materials.current_assignments()  # resolved against the new library
        self.is_sheet_metal_library = self._materials.is_sheet_metal_library(reference.id)
        self.library_rows = (
            self._support.rows_for_library(m.name for m in self.library.materials)
            if self.is_sheet_metal_library
            else ()
        )
        # The first sheet metal library starts from the part's preferences row; after that the user's filters stand.
        if self.is_sheet_metal_library and not self._filter_seeded:
            preference = self.part_preference
            in_use = preference if preference is not None and preference.is_material_table_entry else None
            self.filter = self._support.default_filter(in_use, self.library_rows)
            self._filter_seeded = True
        self._refresh_material_tree()
        self._changed(Section.FILTERS, Section.ASSIGNMENTS)

    def set_filter(self, row_filter: SheetMetalRowFilter) -> None:
        """Pending entries keep the row they were staged with; only what can be picked next changes."""
        self.filter = row_filter
        self._refresh_material_tree()

    def clear_filter(self) -> None:
        self.set_filter(NO_FILTER)

    def set_search(self, text: str | None) -> None:
        """Narrows the material tree as the user types. Unchanged words redraw nothing (a keystroke that only adds a
        space, say)."""
        search = MaterialSearch.parse(text)
        if search == self.search:
            return
        self.search = search
        # Only the tree: the filter dropdowns stay as they are. The rebuilt tree has no selection, so neither do we.
        self.selected_pick = None
        self._changed(Section.MATERIALS)

    def material_tree(self) -> tuple[tuple[MaterialCategoryNode, ...], Mapping[str, tuple[SheetMetalMaterialRow, ...]]]:
        """The categories, and for a sheet metal library the rows under each material (by case-folded name). A filter
        hides materials with no row left; with none, every material is listed. The search then keeps the materials
        and rows it matches; a material whose rows all fail goes with them."""
        library = self.library
        if library is None:
            return (), {}
        search = self.search
        if not self.is_sheet_metal_library:
            materials = tuple(m for m in library.materials if search.matches_material(m))
            return self._materials.category_tree(dataclasses.replace(library, materials=materials)), {}
        by_name = {m.name.casefold(): m for m in library.materials}
        rows_by_material: dict[str, list[SheetMetalMaterialRow]] = {}
        for row in self.filtered_rows:
            key = row.physical_material_name.casefold()
            parent = by_name.get(key)
            if parent is not None and search.matches_row(parent, row):
                rows_by_material.setdefault(key, []).append(row)
        has_rows = {r.physical_material_name.casefold() for r in self.filtered_rows}

        def listed(m: Material) -> bool:
            key = m.name.casefold()
            if key in rows_by_material:
                return True
            if not self.filter.is_empty or key in has_rows:
                return False  # filtered out, or every row of it failed the search
            return search.matches_material(m)  # no row at all: listed on its own name

        materials = tuple(m for m in library.materials if listed(m))
        categories = self._materials.category_tree(dataclasses.replace(library, materials=materials))
        return categories, {k: tuple(v) for k, v in rows_by_material.items()}

    def pick(self, pick: MaterialPick | None) -> None:
        self.selected_pick = pick

    def material_named(self, name: str | None) -> Material | None:
        library = self.library
        if library is None or name is None:
            return None
        return next((m for m in library.materials if same_text(m.name, name)), None)

    def picked_sheet_metal_material(self) -> MaterialPick | None:
        """What Apply/OK act on when nothing is pending: the selected row, else the only row the filters leave."""
        if not self.is_sheet_metal_library or self.library is None:
            return None
        if self.selected_pick is not None and self.selected_pick.row is not None:
            return self.selected_pick
        if len(self.filtered_rows) != 1:
            return None
        row = self.filtered_rows[0]
        material = self.material_named(row.physical_material_name)
        return MaterialPick(material, row) if material is not None else None

    def _refresh_material_tree(self) -> None:
        if self.library is None:
            return
        if not self.is_sheet_metal_library:
            self.filtered_rows = ()
        else:
            self.filter = normalized(self.filter, self.library_rows)
            self._sheet_metal.standard_selection.selected = self.filter.standard
            self.filtered_rows = self.filter.apply(self.library_rows)
        self.selected_pick = None
        self._changed(Section.MATERIALS, Section.FILTERS)

    # ---- Quick selection ----

    @property
    def part_has_solid(self) -> bool:
        return any(self._support.is_solid(b) for b in self.bodies)

    def all_solids(self) -> tuple[BodyId, ...]:
        return tuple(b.id for b in self.bodies if self._support.is_solid(b))

    def unassigned_solids(self) -> tuple[BodyId, ...] | None:
        """None, after saying so, when every solid already has a material."""
        unassigned = {a.body_id for a in self.assignments.values() if a.material_name is None}
        ids = tuple(b.id for b in self.bodies if self._support.is_solid(b) and b.id in unassigned)
        if not ids:
            self._dialogs.show_error(self.text.every_solid_has_material)
            return None
        return ids

    def with_solids_added(
        self, bodies: Iterable[BodyInfo], selected_ids: Sequence[BodyId]
    ) -> tuple[BodyId, ...] | None:
        """The selection with the solid bodies among `bodies` added; None, after saying so, when there are none."""
        solids = [b.id for b in bodies if self._support.is_solid(b)]
        if not solids:
            self._dialogs.show_error(self.text.no_solid_body_in_rows)
            return None
        return tuple(dict.fromkeys([*selected_ids, *solids]))

    # ---- Staging an assignment ----

    def stage(self, pick: MaterialPick, selected_ids: Sequence[BodyId]) -> bool:
        """Add to pending (README: A). False when nothing was staged."""
        if self.is_sheet_metal_library and pick.row is None:
            # A sheet metal library assigns its rows (standard, grade, thickness), never the bare grade.
            self._dialogs.show_error(self.text.pick_sheet_metal_option(pick.material.name))
            return False
        self._materials.rescan()
        targets = self._selected_targets(selected_ids)
        if targets is None:
            return False
        text = self._materials_text
        claims = claims_by_body(self.pending)
        already = [b for b in targets if self._already_has(b, pick)]
        not_staged = [
            text.body_line(
                b.name,
                self.text.already_has(pick.material.name)
                + (self.text.earlier_pending_change_removed_suffix if b.id in claims else ""),
            )
            for b in already
        ]
        if already:
            self.pending = without_bodies(self.pending, {b.id for b in already})
        remaining = [b for b in targets if b not in already]
        staged: PendingAssignment | None = None
        replaced: list[str] = []
        warnings: list[str] = []

        if remaining:
            entry = self._checked_entry(pick, remaining)
            if entry is None:
                self._changed(Section.PENDING, Section.ASSIGNMENTS)
                return False
            confirmed = self._ask_confirmations(entry)
            not_staged += [
                text.body_line(r.body.name, text.blocked(r.message))
                for r in entry.rows
                if r.status is PendingBodyStatus.BLOCKED
            ]
            not_staged += [
                text.body_line(r.body.name, self.text.skipped_not_confirmed)
                for r in entry.rows
                if r.status is PendingBodyStatus.NEEDS_CONFIRMATION and r.body.id not in confirmed
            ]
            rows = tuple(
                r
                for r in entry.rows
                if r.status is PendingBodyStatus.OK
                or (r.status is PendingBodyStatus.NEEDS_CONFIRMATION and r.body.id in confirmed)
            )
            if rows:
                staged = dataclasses.replace(entry, rows=rows, confirmed=frozenset(confirmed))
                replaced = [
                    text.body_line(r.body.name, self.text.pending_removal_replaced)
                    for r in rows
                    if isinstance(claims.get(r.body.id), PendingRemoval)
                ]
                self.pending = [*without_bodies(self.pending, set(staged.body_ids)), staged]
                warnings = [
                    text.body_line(r.body.name, r.message)
                    for r in rows
                    if r.status is PendingBodyStatus.OK and r.message and r.message.strip()
                ]

        self._report_staging(pick.display_name, staged, not_staged, replaced, warnings, only_already=not remaining)
        self._changed(Section.PENDING, Section.ASSIGNMENTS)
        return staged is not None

    def _already_has(self, body: BodyInfo, pick: MaterialPick) -> bool:
        """True when assigning `pick` would change nothing (for sheet metal, the preferences already are its row)."""
        if not same_text(self._material_of(body.id), pick.material.name):
            return False
        row = pick.row
        if row is None or body.kind is not BodyKind.SHEET_METAL:
            return True
        current = self.part_preference.row if self.part_preference is not None else None
        return current is not None and same_text(current.name, row.name)

    def _checked_entry(self, pick: MaterialPick, targets: Sequence[BodyInfo]) -> PendingAssignment | None:
        """The planned entry, or None after saying why: a sheet metal body with no row picked, or a conflict."""
        entry = self._plan(pick.material, pick.row, targets)
        # Never guess a row from the material. Bodies a rule blocks keep that rule's message.
        if pick.row is None and any(
            r.body.kind is BodyKind.SHEET_METAL and r.status is not PendingBodyStatus.BLOCKED for r in entry.rows
        ):
            self._dialogs.show_error(self.text.sheet_metal_needs_row(pick.material.name))
            return None
        conflict = self._find_conflict(pick.material, pick.row, [r.body for r in entry.rows])
        if conflict is not None:
            self._dialogs.show_error(conflict)
            return None
        return entry

    def _ask_confirmations(self, entry: PendingAssignment) -> set[BodyId]:
        """One all-or-nothing question for the bodies whose rules want confirmation; the ids confirmed."""
        needing = [r for r in entry.rows if r.status is PendingBodyStatus.NEEDS_CONFIRMATION]
        if not needing:
            return set()
        text = self._materials_text
        question = text.confirm_bodies(
            len(needing), entry.material.name, (text.body_line(r.body.name, r.message or "") for r in needing)
        )
        return {r.body.id for r in needing} if self._dialogs.ask(question) else set()

    def _report_staging(
        self,
        display_name: str,
        staged: PendingAssignment | None,
        not_staged: Sequence[str],
        replaced: Sequence[str],
        warnings: Sequence[str],
        *,
        only_already: bool,
    ) -> None:
        """One message for what the pending tree does not show; none for a clean add."""
        text = self.text
        sections = [
            text.section(header, lines)
            for header, lines in (
                (text.not_added_header, not_staged),
                (text.replaced_header, replaced),
                (text.warnings_header, warnings),
            )
            if lines
        ]
        if not sections:
            return
        details = text.join_sections(sections)
        if staged is not None:
            self._dialogs.show_info(text.title, text.added_to_pending(display_name, len(staged.rows), details))
        elif only_already:
            self._dialogs.show_info(text.title, text.nothing_added_to_pending(details))  # nothing went wrong
        else:
            self._dialogs.show_error(text.not_added_to_pending(display_name, details))

    # ---- Staging a removal ----

    def stage_removal(self, body_ids: Sequence[BodyId]) -> None:
        """Remove material (README: B)."""
        if not body_ids:
            self._dialogs.show_error(self.text.select_bodies_to_remove)
            return
        requested = set(body_ids)
        bodies = [b for b in self.bodies if b.id in requested]
        claims = claims_by_body(self.pending)
        no_material = [b for b in bodies if self._material_of(b.id) is None]
        to_remove = [b for b in bodies if b not in no_material]
        text = self._materials_text

        not_staged = [text.body_line(b.name, text.has_no_material) for b in no_material]
        replaced: list[str] = []
        for b in to_remove:
            claim = claims.get(b.id)
            if isinstance(claim, PendingAssignment):
                name = self._support.label(claim.material.name, claim.row)
                replaced.append(text.body_line(b.name, self.text.pending_assignment_replaced(name)))

        if to_remove:
            ids = {b.id for b in to_remove}
            existing = removal_of(self.pending)
            kept = [r for r in existing.rows if r.body.id not in ids] if existing is not None else []
            removal = PendingRemoval((*kept, *(PendingBodyRow(b, PendingBodyStatus.OK) for b in to_remove)))
            others = [e for e in self.pending if not isinstance(e, PendingRemoval)]
            self.pending = [removal, *without_bodies(others, ids)]

        sections = [
            self.text.section(header, lines)
            for header, lines in ((self.text.not_added_header, not_staged), (self.text.replaced_header, replaced))
            if lines
        ]
        if sections:
            details = self.text.join_sections(sections)
            self._dialogs.show_info(
                self.text.title,
                self.text.removal_added_to_pending(len(to_remove), details)
                if to_remove
                else self.text.nothing_to_remove(details),
            )
        self._changed(Section.PENDING, Section.ASSIGNMENTS)

    # ---- Removing from pending (the part is not touched) ----

    def remove_from_pending(
        self, entries: Collection[PendingEntry | PendingPreferred], body_ids: Collection[BodyId]
    ) -> None:
        """Drops whole `entries` and single `body_ids`. A removed checked entry leaves its preferred change pending."""
        if any(isinstance(e, PendingPreferred) for e in entries):
            self._staged_preferred = None
        kept = [e for e in self.pending if not any(e is x for x in entries)]
        self.pending = without_bodies(kept, set(body_ids))
        self._changed(Section.PENDING, Section.ASSIGNMENTS)

    def clear_pending(self) -> None:
        self.pending = []
        self._staged_preferred = None
        self._changed(Section.PENDING, Section.ASSIGNMENTS)

    # ---- Preferred material (README: F) ----

    @property
    def is_sheet_metal_part(self) -> bool:
        return any(b.kind is BodyKind.SHEET_METAL for b in self.bodies)

    @property
    def pending_preferred(self) -> str | None:
        """The preferred material Apply will write, or None when it does not change."""
        if not self.is_sheet_metal_part:
            return self._staged_preferred
        target, claimed = self._sheet_metal_preferred()
        if target is None:
            return None
        return target if claimed or not same_text(target, self.part_preferred) else None

    @property
    def effective_preferred(self) -> str | None:
        """What the part's preferred material will be after Apply."""
        if self.is_sheet_metal_part:
            return self._sheet_metal_preferred()[0]
        return self._staged_preferred or self.part_preferred

    @property
    def preferred_changed(self) -> bool:
        """True when Apply will write the attribute (never to clear it: the save gate refuses that)."""
        effective = self.effective_preferred
        return effective is not None and not same_text(effective, self.part_preferred)

    @property
    def preferred_on_entry(self) -> bool:
        """True when a pending assignment carries the pending preferred material, so its box shows the change."""
        preferred = self.pending_preferred
        return preferred is not None and any(
            isinstance(e, PendingAssignment) and same_text(e.material.name, preferred) for e in self.pending
        )

    @property
    def pending_count(self) -> int:
        """Pending entries as the pending tree shows them: the preferred change counts when it is its own entry."""
        own = self.pending_preferred is not None and not self.preferred_on_entry
        return len(self.pending) + (1 if own else 0)

    @property
    def has_changes(self) -> bool:
        return bool(self.pending) or self.preferred_changed

    def can_unset_preferred(self, material: str) -> bool:
        """True when `material` is preferred by a pending change. The part's own value cannot be unset."""
        return (
            not self.is_sheet_metal_part
            and self._staged_preferred is not None
            and same_text(material, self._staged_preferred)
        )

    def toggle_preferred(self, material: str) -> None:
        """The menu's Set as preferred, or Remove as preferred on the material that already is the preferred one."""
        if self.can_unset_preferred(material):
            self.drop_preferred_change()
        else:
            self.set_preferred(material)

    def set_preferred(self, material: str) -> None:
        """Stages `material` as preferred. The part's own value drops the change; ignored on a sheet metal part."""
        self._changed(Section.PENDING, Section.ASSIGNMENTS)
        if self.is_sheet_metal_part:
            _log.debug("Set as preferred ignored: on a sheet metal part it follows the sheet metal body.")
            return
        if same_text(material, self.part_preferred):
            self._staged_preferred = None
            return
        self._staged_preferred = material
        if self.settings.warn_preferred_not_in_part and not self._on_a_body_after_apply(material):
            self._dialogs.show_info(self.text.title, self.text.preferred_not_on_any_body(material))

    def drop_preferred_change(self) -> None:
        self._staged_preferred = None
        self._changed(Section.PENDING, Section.ASSIGNMENTS)

    def _sheet_metal_preferred(self) -> tuple[str | None, bool]:
        """(the sheet metal material after Apply, whether a pending change decides it)."""
        claims = claims_by_body(self.pending)
        sheet_metal = [b for b in self.bodies if b.kind is BodyKind.SHEET_METAL]
        for b in sheet_metal:
            claim = claims.get(b.id)
            if claim is not None:
                return (claim.material.name if isinstance(claim, PendingAssignment) else None), True
        return (self._material_of(sheet_metal[0].id) if sheet_metal else None), False

    def _on_a_body_after_apply(self, material: str) -> bool:
        claims = claims_by_body(self.pending)
        for b in self.bodies:
            claim = claims.get(b.id)
            after = (
                (claim.material.name if isinstance(claim, PendingAssignment) else None)
                if claim is not None
                else self._material_of(b.id)
            )
            if same_text(after, material):
                return True
        return False

    def _preferred_ready(self) -> bool:
        """The save gate: False, after saying so, when no preferred material would be defined."""
        if self.effective_preferred is not None:
            return True
        self._dialogs.show_error(self.text.preferred_required(self.is_sheet_metal_part))
        return False

    # ---- Sheet Metal Preferences without bodies ----

    def apply_preference_only(self, row: SheetMetalMaterialRow) -> bool:
        """Sets the part's Sheet Metal Preferences to `row` and nothing else. Final, like Apply."""
        result = self._sheet_metal.set_preferences(row)
        self._dialogs.show_result(result, result.value)
        self.refresh()
        return result.ok

    def _apply_picked(self, pick: MaterialPick, selected_ids: Sequence[BodyId]) -> bool:
        """Add to pending, then Apply. With no body selected, sets only the preferences, and only on a part with no
        solid body."""
        if selected_ids:
            return self.stage(pick, selected_ids) and self._preferred_ready() and self._commit()
        row = pick.row
        assert row is not None, "a picked sheet metal material always has its row"
        if self.part_has_solid:
            self._dialogs.show_error(self.text.no_solid_selected_for_row(row.name))
            return False
        question = self._sheet_metal_text.set_preferences_only(row.name, row.describe())
        return self._dialogs.ask(question) and self.apply_preference_only(row)

    # ---- Committing ----

    def _commit(self) -> bool:
        """Applies the pending list (README: C). True when nothing is left pending."""
        self._materials.rescan()
        self._refresh_body_state()
        left: list[PendingEntry] = []
        report: list[str] = []
        removal = removal_of(self.pending)
        if removal is not None:
            self._commit_removal(removal, left, report)
        for entry in [e for e in self.pending if isinstance(e, PendingAssignment)]:
            self._commit_assignment(entry, left, report)
        self.pending = left
        preferred_failed = self._commit_preferred(report)

        if report:
            details = self.text.join_sections(report)
            if left or preferred_failed:
                self._dialogs.show_error(self.text.still_pending(details))
            else:
                self._dialogs.show_info(self.text.title, self.text.applied_with_notes(details))
        self._reload()
        return not left and not preferred_failed

    def _commit_preferred(self, report: list[str]) -> bool:
        """Writes the preferred material (on a sheet metal part, what the body has now). True when the write failed."""
        if self.is_sheet_metal_part:
            target = self._sheet_metal_material_now()
            preferred = target if target is not None and not same_text(target, self.part_preferred) else None
        else:
            preferred = self._staged_preferred
        if preferred is None:
            return False
        result = self._materials.set_preferred_material(preferred)
        if not result.ok:
            report.append(self.text.entry_report(self.text.preferred_entry(preferred), [result.message or ""]))
            return True
        self._staged_preferred = None
        self.part_preferred = preferred
        if self.settings.warn_preferred_not_in_part and not any(
            same_text(a.material_name, preferred) for a in self.assignments.values()
        ):
            report.append(self.text.preferred_not_on_any_body_after_apply(preferred))
        return False

    def _sheet_metal_material_now(self) -> str | None:
        sheet_metal = next((b for b in self.bodies if b.kind is BodyKind.SHEET_METAL), None)
        return self._material_of(sheet_metal.id) if sheet_metal is not None else None

    def _commit_removal(self, removal: PendingRemoval, left: list[PendingEntry], report: list[str]) -> None:
        present, lines = self._still_present(removal)
        failed: list[PendingBodyRow] = []
        if present:
            result = self._materials.clear([b.id for b in present])
            self._refresh_body_state()
            failed = self._not_applied(removal, result.value, lines)
        if failed:
            left.append(dataclasses.replace(removal, rows=tuple(failed)))
        if lines:
            report.append(self.text.entry_report(self.text.remove_material_entry, lines))

    def _commit_assignment(self, old: PendingAssignment, left: list[PendingEntry], report: list[str]) -> None:
        present, lines = self._still_present(old)
        if present:
            entry = self._plan(old.material, old.row, present)
            confirmed = set(old.confirmed)
            failed: list[PendingBodyRow] = []
            conflict = self._find_conflict(old.material, old.row, present)
            if conflict is not None:
                failed = [r.not_applied(self.text.conflicts_with_sheet_metal) for r in entry.rows]
                lines.append(conflict)
            else:
                result = self._apply(entry, confirmed)
                self._refresh_body_state()  # the next entry is planned against what this one did
                failed = self._not_applied(entry, result.value, lines)
            if failed:
                left.append(dataclasses.replace(entry, rows=tuple(failed), confirmed=frozenset(confirmed)))
        if lines:
            report.append(self.text.entry_report(self._support.label(old.material.name, old.row), lines))

    def _apply(self, entry: PendingAssignment, confirmed: set[BodyId]) -> OperationResult[AssignmentReport]:
        """Applies the entry, asking once for bodies that newly need confirmation (a yes joins `confirmed`)."""
        variant = entry.row.name if entry.row is not None else None
        ids = list(entry.body_ids)
        result = self._materials.apply(entry.material, ids, variant=variant, confirmed=frozenset(confirmed))
        if result.needs_confirmation:
            answer = self._dialogs.ask(result.question or "")
            if answer:
                planned = self._materials.plan(entry.material, ids, variant=variant)
                confirmed.update(v.body.id for v in planned.needing_confirmation)
            result = self._materials.apply(
                entry.material, ids, variant=variant, confirmed=frozenset(confirmed), confirm_remaining=answer
            )
        return result

    def _not_applied(
        self, entry: PendingEntry, report: AssignmentReport | None, lines: list[str]
    ) -> list[PendingBodyRow]:
        """The rows left behind, with their reasons; appends a report line per body with something to say."""
        text = self._materials_text
        outcomes = {o.body_id: o for o in report.outcomes} if report is not None else {}
        failed: list[PendingBodyRow] = []
        for row in entry.rows:
            outcome = outcomes.get(row.body.id)
            if outcome is None:
                continue
            if outcome.status in (OutcomeStatus.APPLIED, OutcomeStatus.NO_MATERIAL):
                if outcome.status is OutcomeStatus.APPLIED and outcome.message:
                    lines.append(text.body_line(row.body.name, outcome.message))
                continue
            lines.append(text.body_line(row.body.name, outcome.message or ""))
            if outcome.status is not OutcomeStatus.NOT_IN_PART:
                failed.append(row.not_applied(outcome.message))
        return failed

    def _still_present(self, entry: PendingEntry) -> tuple[list[BodyInfo], list[str]]:
        """The entry's bodies still in the part, and a report line for each one gone."""
        by_id = {b.id: b for b in self.bodies}
        present = [by_id[r.body.id] for r in entry.rows if r.body.id in by_id]
        text = self._materials_text
        gone = [text.body_line(r.body.name, text.no_longer_in_part) for r in entry.rows if r.body.id not in by_id]
        return present, gone

    # ---- Planning ----

    def _selected_targets(self, selected_ids: Sequence[BodyId]) -> list[BodyInfo] | None:
        """The selected bodies, or None after saying why there are none."""
        if not selected_ids:
            self._dialogs.show_error(self.text.select_bodies_first)
            return None
        selected = set(selected_ids)
        targets = [b for b in self.bodies if b.id in selected]
        if not targets:
            self._dialogs.show_error(self.text.selection_not_in_part)
            return None
        return targets

    def _plan(
        self, material: Material, row: SheetMetalMaterialRow | None, targets: Sequence[BodyInfo]
    ) -> PendingAssignment:
        planned = self._materials.plan(material, [b.id for b in targets], variant=row.name if row is not None else None)
        return PendingAssignment(material, row, tuple(PendingBodyRow.of(v) for v in planned.verdicts))

    def _find_conflict(
        self, material: Material, row: SheetMetalMaterialRow | None, targets: Sequence[BodyInfo]
    ) -> str | None:
        """Pending bodies count as what they will have after Apply."""

        def part_row() -> SheetMetalMaterialRow | None:
            return self.part_preference.row if self.part_preference is not None else None

        return self._support.find_conflict(
            material.name, row, targets, self.bodies, self.assignments, for_sheet_metal(self.pending), part_row
        )

    def _material_of(self, body_id: BodyId) -> str | None:
        assignment = self.assignments.get(body_id)
        return assignment.material_name if assignment is not None else None

    # ---- The part ----

    def _refresh_body_state(self) -> None:
        self.bodies = tuple(self._materials.bodies())
        self.assignments = self._materials.current_assignments()
        self.part_preferred = self._materials.preferred_material()
        sheet_metal = [b.id for b in self.bodies if b.kind is BodyKind.SHEET_METAL]
        # Any other part would only log a failed read.
        self.part_preference = (
            self._sheet_metal.read_part_preference() if self._is_sheet_metal_application or sheet_metal else None
        )
        preference = self.part_preference
        if preference is None:
            self.preference_checks = {}
        else:
            thicknesses = self._sheet_metal.body_thicknesses(sheet_metal)
            self.preference_checks = {
                i: self._support.check_body(self._material_of(i), thicknesses.get(i), preference) for i in sheet_metal
            }
        self._changed(Section.ASSIGNMENTS)

    # ---- On open ----

    def check_on_open(self) -> tuple[BodyId, ...] | None:
        """After the first `show` (README: E). The bodies to put in the selection, if any."""
        if self._initial_sync_checked:
            return None
        self._initial_sync_checked = True
        preference = self.part_preference
        if (
            not self.is_sheet_metal_library
            or preference is None
            or not preference.is_material_table_entry
            or not (preference.material_name or "").strip()
        ):
            return None
        sheet_metal = [b for b in self.bodies if b.kind is BodyKind.SHEET_METAL]
        not_in_sync = [
            BodyCheck(b, self.preference_checks[b.id])
            for b in sheet_metal
            if b.id in self.preference_checks
            and self.preference_checks[b.id].status is not SheetMetalPreferenceStatus.IN_SYNC
        ]
        if not not_in_sync:
            return None

        action = SyncAction.NONE
        select: tuple[BodyId, ...] | None = None
        suggestion = self._support.suggested_sync(sheet_metal, not_in_sync, preference)
        if suggestion is not None:
            body, row = suggestion
            if self._stage_preference_sync(body, row):
                action = SyncAction.STAGED
            else:
                select, action = (body.id,), SyncAction.SELECTED
        self._dialogs.show_info(
            self.text.sheet_metal_preferences_title, self._support.open_message(preference, not_in_sync, action)
        )
        return select

    def _stage_preference_sync(self, body: BodyInfo, row: SheetMetalMaterialRow) -> bool:
        """Stages `row` for `body` without asking: a reassignment counts as confirmed, anything else is asked at Apply.
        False when the library lacks the material or a rule blocks it."""
        material = self.material_named(row.physical_material_name)
        if material is None:
            return False
        planned = self._materials.plan(material, [body.id], variant=row.name)
        if planned.blocked:
            return False
        only_reassignment = all(
            o.reason_code == MaterialsCodes.REASSIGN
            for e in planned.plan.body_evaluations
            if e.body_id == body.id and e.requires_confirmation
            for o in e.confirmation_outcomes
        )
        confirmed = frozenset({body.id}) if only_reassignment and planned.needing_confirmation else frozenset[BodyId]()
        rows = tuple(PendingBodyRow.of(v) for v in planned.verdicts)
        self.pending.append(PendingAssignment(material, row, rows, confirmed))
        self._changed(Section.PENDING, Section.ASSIGNMENTS)
        return True


def normalized(row_filter: SheetMetalRowFilter, rows: Sequence[SheetMetalMaterialRow]) -> SheetMetalRowFilter:
    """Each value the other filters no longer offer becomes "any"; a kept value takes the option's own spelling."""

    def keep(value: Any, options: Sequence[Any], same: Callable[[Any, Any], bool]) -> Any:
        return next((o for o in options if same(o, value)), None) if value is not None else None

    return SheetMetalRowFilter(
        keep(row_filter.standard, row_filter.standard_options(rows), same_text),
        keep(row_filter.physical_material_name, row_filter.physical_material_options(rows), same_text),
        keep(row_filter.thickness, row_filter.thickness_options(rows), thickness_matches),
        keep(row_filter.bend_radius, row_filter.bend_radius_options(rows), same_text),
    )
