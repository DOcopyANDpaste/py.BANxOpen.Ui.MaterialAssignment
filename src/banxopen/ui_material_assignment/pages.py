"""The order in which the dialog's tab-page trees are built, NX-free so it is tested without NX.

NX builds a tab page's tree control only once that page has been made active, and columns (and the nodes after them)
only take on a built control. A user's tab switch arrives in `update_cb` *before* NX builds the page, and with a
TabControl `dialogShown_cb` does not fire again afterwards, so work queued for "the next set-up" waited forever. The
sequence here is the one that cannot hit an unbuilt control:

1. page built: at dialog show, each page that is not built is made active in turn, then the user's page is restored.
   This re-enters the dialog's callbacks (a tab change fires `update_cb`; the C# Explorer version re-fired
   `dialogShown_cb` and recursed without end), so it is guarded;
2. columns: inserted, then confirmed by asking the tree. A page whose columns do not take is not drawn;
3. nodes: the page's latest rows, drawn only on a page that passed 2 (`TreeBinding.show` does parent before child);
4. later redraws go straight to any built page, current or not;
5. `reconcile`, called at the end of every callback, redoes 2-3 for a page NX rebuilt without its columns (after
   Apply, say) or whose rows are waiting, from the latest rows.

Every step that does work or fails is logged as a warning, so one run in NX shows the real sequence in the syslog.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

_log = logging.getLogger(__name__)


class TreePort(Protocol):
    """One tab page's tree, as the sequence needs it. `MaterialAssignmentView` adapts the NX blocks."""

    @property
    def label(self) -> str: ...

    def is_built(self) -> bool:
        """The tree's control exists now, with all its columns. Asked of NX every time, never remembered."""
        ...

    def insert_columns(self) -> None:
        """Best effort, per column: a column that does not take is logged; `is_built` says whether they all did."""
        ...

    def has_lost_rows(self) -> bool:
        """The control kept its columns but its nodes are gone (NX emptied it behind the binding)."""
        ...

    def draw(self, rows: Sequence[Any]) -> bool:
        """Replaces the tree's rows. False when NX refused: the rows are then kept and drawn again later."""
        ...


class TabPort(Protocol):
    @property
    def active_page(self) -> int | None: ...

    def activate(self, page: int) -> None: ...


@dataclass(slots=True)
class _Page:
    port: TreePort
    latest: Sequence[Any] | None = None
    """The last rows the presenter asked for: what a rebuilt control is refilled with."""
    needs_draw: bool = False


class PageSequencer:
    def __init__(self, tabs: TabPort | None, pages: Sequence[TreePort]) -> None:
        """`pages` in tab order: page i is `tabs` page i."""
        self._tabs = tabs
        self._pages = [_Page(p) for p in pages]
        self._building = False

    @property
    def is_building(self) -> bool:
        """True while `build_all` switches pages: the callbacks that fires must not start their own work."""
        return self._building

    def build_all(self) -> None:
        """Steps 1-3 for every page. Only pages that are not built are visited, so this is cheap once they are; call it
        from every `dialogShown_cb`. Re-entry while it runs is a no-op."""
        if self._building:
            _log.warning("TRACE pages: build requested while building; ignored (re-entry)")
            return
        self._building = True
        tabs = self._tabs
        original = tabs.active_page if tabs is not None else None
        try:
            for index, page in enumerate(self._pages):
                if page.port.is_built() and not page.port.has_lost_rows():
                    self._draw_if_needed(page)
                    continue
                if tabs is not None and tabs.active_page != index:
                    _log.warning("TRACE pages: activating page %d (%s) to have NX build it", index, page.port.label)
                    tabs.activate(index)
                self._prepare(page)
        finally:
            if tabs is not None and original is not None and tabs.active_page != original:
                _log.warning("TRACE pages: restoring page %d", original)
                tabs.activate(original)
            self._building = False

    def show(self, page: int, rows: Sequence[Any]) -> None:
        """Step 4: keep `rows` as the page's latest, and draw them now if the page is built."""
        state = self._pages[page]
        state.latest = rows
        state.needs_draw = True
        if self._building:
            return  # build_all draws each page as it gets to it
        if state.port.is_built():
            self._draw_if_needed(state)
        else:
            _log.warning("TRACE pages: %s not built yet; %d row(s) kept for later", state.port.label, len(rows))

    def reconcile(self) -> None:
        """Step 5, for every page: columns back where NX dropped them, then any rows that are waiting."""
        if self._building:
            return
        for state in self._pages:
            if not state.port.is_built() or state.port.has_lost_rows():
                self._prepare(state)
            else:
                self._draw_if_needed(state)

    def _prepare(self, state: _Page) -> None:
        """Steps 2-3 for one page."""
        port = state.port
        if not port.is_built():
            _log.warning("TRACE pages: %s: inserting columns", port.label)
            port.insert_columns()
            if not port.is_built():
                _log.warning("TRACE pages: %s: columns did not take (control not built); rows kept", port.label)
                state.needs_draw = state.latest is not None
                return
        # Fresh columns, or nodes NX dropped: the control was (re)built, so whatever it showed is gone.
        state.needs_draw = state.latest is not None
        self._draw_if_needed(state)

    @staticmethod
    def _draw_if_needed(state: _Page) -> None:
        if not state.needs_draw or state.latest is None:
            return
        if state.port.draw(state.latest):
            state.needs_draw = False
        else:
            _log.warning("TRACE pages: %s: NX refused the rows; kept for the next reconcile", state.port.label)
