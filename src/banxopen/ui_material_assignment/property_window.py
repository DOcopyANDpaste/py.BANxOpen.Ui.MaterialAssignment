"""The modal material property popup (MaterialDisplay_UIBlock.dlx). Launch it only from a button's update_cb
(README: NX Open notes, Opening a second Block UI dialog)."""

# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false

from __future__ import annotations

import logging

import NXOpen
import NXOpen.BlockStyler

from banxopen.foundation.nx import nx_error_detail
from banxopen.foundation.ui import NxMessenger, TreeBinding, existing_bitmap
from banxopen.materials import Material, MaterialPropertyValue
from banxopen.ui_material_assignment.material_display_generated import MaterialDisplay_UIBlock
from banxopen.ui_material_assignment.rows import property_columns, property_rows
from banxopen.ui_material_assignment.text import UiText
from banxopen.ui_material_assignment.view import size_tree

_log = logging.getLogger(__name__)

IMAGE_LABEL = "lbl_Image"
PROPERTY_TREE = "MaterialPropTree"
TREE_SIZE = (560, 420)
"""The property tree's width and height, in pixels, when the window opens (its columns, rows.py, take 510)."""


class _Popup(MaterialDisplay_UIBlock):
    def __init__(self, material: Material, text: UiText) -> None:
        self._material = material
        self._text = text
        self._shown = False
        super().__init__()  # generated: creates the dialog and registers its callbacks
        # The Styler generates no cancel callback.
        self.theDialog.AddCancelHandler(self.cancel_cb)

    def cancel_cb(self) -> int:
        return 0

    def initialize_cb(self) -> None:
        """The title and the opening size: both have to be set before NX lays the dialog out."""
        super().initialize_cb()  # generated: finds the blocks
        top = self.theDialog.TopBlock
        title = self._text.property_window_title(self._material.name)
        try:
            top.Label = title  # the dialog's own title is its top block's label
        except Exception as ex:  # noqa: BLE001  (an NX refusal of any kind: the title is cosmetic)
            _log.warning("Material property window title '%s' could not be set: %s", title, ex)
        size_tree(top.FindBlock(PROPERTY_TREE), *TREE_SIZE)

    def dialogShown_cb(self) -> None:  # noqa: N802  (Styler name)
        """Fills the tree once: this can fire again, and inserting a column twice throws."""
        try:
            if self._shown:
                return
            self._shown = True
            self._fill()
        except Exception as ex:  # noqa: BLE001  (boundary: an NX callback)
            _log.exception("The material property window could not be filled")
            NxMessenger(self._text.title).show_error(self._text.property_window_failed(str(ex)))

    def _fill(self) -> None:
        top = self.theDialog.TopBlock
        material = self._material
        image = top.FindBlock(IMAGE_LABEL)
        if image is not None:
            image.Label = material.name
            try:
                image.Bitmap = existing_bitmap(material.image_path)
            except NXOpen.NXException as ex:
                _log.warning(
                    "Material property bitmap '%s' could not be set: %s", material.image_path, nx_error_detail(ex)
                )
        tree = top.FindBlock(PROPERTY_TREE)
        if tree is None:
            _log.warning("Material property block '%s' is missing.", PROPERTY_TREE)
            return
        for column_id, title, width in property_columns(self._text):
            tree.InsertColumn(column_id, title, width)
            tree.SetColumnResizePolicy(column_id, NXOpen.BlockStyler.Tree.ColumnResizePolicy.ConstantWidth)
        TreeBinding[MaterialPropertyValue](tree).show(property_rows(material, self._text))


class MaterialPropertyWindow:
    def __init__(self, text: UiText | None = None) -> None:
        self._text = text or UiText.DEFAULT

    def show(self, material: Material) -> None:
        popup: _Popup | None = None
        try:
            popup = _Popup(material, self._text)
            popup.Launch()
        except Exception as ex:  # noqa: BLE001  (boundary: an NX callback)
            _log.exception("The material property window could not be opened")
            NxMessenger(self._text.title).show_error(
                self._text.property_window_failed(f"{ex}\n{self._text.property_window_dlx_missing}")
            )
        finally:
            if popup is not None:
                popup.Dispose()
