"""The tab-page build sequence (pages.py), against a fake that behaves as NX does: a page's control is built only once
the page has been made active, columns only take on a built control, rows are refused without them, and Apply can
rebuild a control empty."""

from __future__ import annotations

from collections.abc import Callable

from banxopen.ui_material_assignment.pages import PageSequencer

COLUMNS = 3


class FakeNx:
    def __init__(self, *, builds_on_activate: bool = True) -> None:
        self.builds_on_activate = builds_on_activate
        self.built: set[int] = {0}  # the page open when the dialog is shown is built
        self.events: list[tuple] = []


class FakeTree:
    def __init__(self, nx: FakeNx, index: int, label: str) -> None:
        self.nx, self.index, self._label = nx, index, label
        self.columns = 0
        self.rows: tuple | None = None
        self.lost_rows = False
        self.refuse_next_draw = False

    @property
    def label(self) -> str:
        return self._label

    def is_built(self) -> bool:
        return self.index in self.nx.built and self.columns >= COLUMNS

    def insert_columns(self) -> None:
        if self.index in self.nx.built:
            self.columns = COLUMNS
            self.nx.events.append(("columns", self._label))
        else:
            self.nx.events.append(("columns not taken", self._label))

    def has_lost_rows(self) -> bool:
        return self.lost_rows

    def draw(self, rows) -> bool:
        if not self.is_built() or self.refuse_next_draw:
            self.refuse_next_draw = False
            self.nx.events.append(("refused", self._label))
            return False
        self.rows = tuple(rows)
        self.lost_rows = False
        self.nx.events.append(("draw", self._label, self.rows))
        return True

    def rebuild_empty(self) -> None:
        """What NX does to a control after Apply: recreated, without columns or nodes."""
        self.columns = 0
        self.rows = None


class FakeTabs:
    def __init__(self, nx: FakeNx, on_activate: Callable[[], None] | None = None) -> None:
        self.nx = nx
        self.page = 0
        self.activations: list[int] = []
        self.on_activate = on_activate

    @property
    def active_page(self) -> int | None:
        return self.page

    def activate(self, page: int) -> None:
        self.page = page
        self.activations.append(page)
        if self.nx.builds_on_activate:
            self.nx.built.add(page)
        if self.on_activate is not None:
            self.on_activate()  # the update_cb / dialogShown_cb a page change fires


def setup(*, builds_on_activate: bool = True):
    nx = FakeNx(builds_on_activate=builds_on_activate)
    trees = [FakeTree(nx, 0, "material"), FakeTree(nx, 1, "current"), FakeTree(nx, 2, "pending")]
    tabs = FakeTabs(nx)
    return nx, trees, tabs, PageSequencer(tabs, trees)


def events_for(nx: FakeNx, label: str) -> list[str]:
    return [e[0] for e in nx.events if e[1] == label]


def test_build_all_builds_every_page_and_restores_the_users_page():
    _nx, trees, tabs, pages = setup()
    tabs.page = 0

    pages.build_all()

    assert all(t.is_built() for t in trees)
    assert tabs.activations == [1, 2, 0]
    assert tabs.page == 0


def test_rows_rendered_before_the_build_are_drawn_by_it_after_the_columns():
    nx, trees, _tabs, pages = setup()
    pages.show(1, ["Steel"])
    pages.show(2, ["Steel entry"])

    pages.build_all()

    assert trees[1].rows == ("Steel",) and trees[2].rows == ("Steel entry",)
    for label in ("current", "pending"):
        assert events_for(nx, label) == ["columns", "draw"]


def test_columns_are_inserted_before_any_draw_on_every_page():
    nx, _trees, _tabs, pages = setup()
    for page in range(3):
        pages.show(page, [f"row {page}"])

    pages.build_all()
    pages.reconcile()

    for label in ("material", "current", "pending"):
        seen = events_for(nx, label)
        assert "draw" in seen
        assert seen.index("columns") < seen.index("draw")


def test_rows_for_a_built_page_are_drawn_at_once_even_when_another_page_is_showing():
    _nx, trees, tabs, pages = setup()
    pages.build_all()
    tabs.page = 0

    pages.show(2, ["new entry"])

    assert trees[2].rows == ("new entry",)


def test_a_build_reentered_by_the_page_change_callbacks_does_not_recurse():
    nx = FakeNx()
    trees = [FakeTree(nx, 0, "material"), FakeTree(nx, 1, "current"), FakeTree(nx, 2, "pending")]
    tabs = FakeTabs(nx)
    pages = PageSequencer(tabs, trees)

    def page_change_callbacks() -> None:
        pages.build_all()  # dialogShown_cb
        pages.reconcile()  # update_cb

    tabs.on_activate = page_change_callbacks

    pages.build_all()

    assert tabs.activations == [1, 2, 0]
    assert all(t.is_built() for t in trees)


def test_a_second_build_visits_no_page_once_all_are_built():
    _nx, _trees, tabs, pages = setup()
    pages.build_all()
    tabs.activations.clear()

    pages.build_all()

    assert tabs.activations == []


def test_a_page_nx_builds_later_is_filled_by_the_next_reconcile():
    nx, trees, _tabs, pages = setup(builds_on_activate=False)
    pages.show(2, ["Steel entry"])
    pages.build_all()
    assert trees[2].rows is None  # not built yet: kept, nothing drawn on it

    nx.built.add(2)  # the user opens the tab: NX builds it after the callback returns
    pages.reconcile()  # the next callback

    assert trees[2].rows == ("Steel entry",)
    assert events_for(nx, "pending")[-2:] == ["columns", "draw"]


def test_a_control_rebuilt_after_apply_gets_its_columns_and_latest_rows_back():
    nx, trees, _tabs, pages = setup()
    pages.build_all()
    pages.show(1, ["before apply"])
    pages.show(1, ["after apply"])

    trees[1].rebuild_empty()
    pages.reconcile()

    assert trees[1].columns == COLUMNS
    assert trees[1].rows == ("after apply",)
    assert events_for(nx, "current")[-2:] == ["columns", "draw"]


def test_a_refresh_redraws_every_page_from_the_latest_rows():
    _nx, trees, _tabs, pages = setup()
    pages.build_all()
    for page in range(3):
        pages.show(page, [f"old {page}"])
        pages.show(page, [f"latest {page}"])

    assert [t.rows for t in trees] == [("latest 0",), ("latest 1",), ("latest 2",)]


def test_rows_nx_dropped_behind_the_binding_are_redrawn():
    _nx, trees, _tabs, pages = setup()
    pages.build_all()
    pages.show(0, ["Steel"])
    trees[0].rows = None
    trees[0].lost_rows = True

    pages.reconcile()

    assert trees[0].rows == ("Steel",)


def test_refused_rows_are_kept_and_drawn_by_the_next_reconcile():
    _nx, trees, _tabs, pages = setup()
    pages.build_all()
    trees[1].refuse_next_draw = True

    pages.show(1, ["Steel"])
    assert trees[1].rows is None

    pages.reconcile()
    assert trees[1].rows == ("Steel",)


def test_reconcile_with_nothing_waiting_draws_nothing():
    nx, _trees, _tabs, pages = setup()
    pages.show(0, ["Steel"])
    pages.build_all()
    nx.events.clear()

    pages.reconcile()

    assert nx.events == []


def test_without_a_tab_control_the_open_page_is_still_built_and_drawn():
    nx = FakeNx()
    tree = FakeTree(nx, 0, "material")
    pages = PageSequencer(None, [tree])
    pages.show(0, ["Steel"])

    pages.build_all()

    assert tree.rows == ("Steel",)
