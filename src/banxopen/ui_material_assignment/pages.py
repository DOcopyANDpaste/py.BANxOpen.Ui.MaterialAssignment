"""The order the tab-page trees are built in: page, columns, rows (README: NX Open notes). Tested without NX.
Failures are logged as warnings; normal steps at debug (`BANXOPEN_DEBUG=1` shows them)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

_log = logging.getLogger(__name__)


class TreePort(Protocol):
    """One tab page's tree. `MaterialAssignmentView` adapts the NX blocks."""

    @property
    def label(self) -> str: ...

    def is_built(self) -> bool:
        """The tree's control exists now, with all its columns."""
        ...

    def insert_columns(self) -> None:
        """Best effort, per column; `is_built` says whether they all took."""
        ...

    def has_lost_rows(self) -> bool:
        """NX emptied the control behind the binding."""
        ...

    def draw(self, rows: Sequence[Any]) -> bool:
        """Replaces the tree's rows. False when NX refused; the rows are kept for later."""
        ...


class TabPort(Protocol):
    @property
    def active_page(self) -> int | None: ...

    def activate(self, page: int) -> None: ...


@dataclass(slots=True)
class _Page:
    port: TreePort
    latest: Sequence[Any] | None = None
    """The last rows asked for: what a rebuilt control is refilled with."""
    needs_draw: bool = False


class PageSequencer:
    def __init__(self, tabs: TabPort | None, pages: Sequence[TreePort]) -> None:
        """`pages` in tab order: page i is `tabs` page i."""
        self._tabs = tabs
        self._pages = [_Page(p) for p in pages]
        self._building = False

    @property
    def is_building(self) -> bool:
        """True while `build_all` switches pages: the callbacks this fires must do no tree work."""
        return self._building

    def build_all(self) -> None:
        """Builds every page not yet built; cheap once they are. Call from every `dialogShown_cb`."""
        if self._building:
            _log.debug("pages: build requested while building; ignored (re-entry)")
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
                    _log.debug("pages: activating page %d (%s) to have NX build it", index, page.port.label)
                    tabs.activate(index)
                self._prepare(page)
        finally:
            if tabs is not None and original is not None and tabs.active_page != original:
                _log.debug("pages: restoring page %d", original)
                tabs.activate(original)
            self._building = False

    def show(self, page: int, rows: Sequence[Any]) -> None:
        """Keeps `rows` as the page's latest, and draws them now if the page is built."""
        state = self._pages[page]
        state.latest = rows
        state.needs_draw = True
        if self._building:
            return  # build_all draws each page as it gets to it
        if state.port.is_built():
            self._draw_if_needed(state)
        else:
            _log.warning("pages: %s not built yet; %d row(s) kept for later", state.port.label, len(rows))

    def reconcile(self) -> None:
        """Columns back where NX dropped them, then any rows that are waiting."""
        if self._building:
            return
        for state in self._pages:
            if not state.port.is_built() or state.port.has_lost_rows():
                self._prepare(state)
            else:
                self._draw_if_needed(state)

    def _prepare(self, state: _Page) -> None:
        """Columns, then rows, for one page."""
        port = state.port
        if not port.is_built():
            _log.debug("pages: %s: inserting columns", port.label)
            port.insert_columns()
            if not port.is_built():
                _log.warning("pages: %s: columns did not take (control not built); rows kept", port.label)
                state.needs_draw = state.latest is not None
                return
        # The control was (re)built: whatever it showed is gone.
        state.needs_draw = state.latest is not None
        self._draw_if_needed(state)

    @staticmethod
    def _draw_if_needed(state: _Page) -> None:
        if not state.needs_draw or state.latest is None:
            return
        if state.port.draw(state.latest):
            state.needs_draw = False
        else:
            _log.warning("pages: %s: NX refused the rows; kept for the next reconcile", state.port.label)
