"""The material property popup, opened by the main dialog's "Material Properties..." button (`btn_MatProp`).

MaterialDisplay_UIBlock.dlx is a plain Block UI dialog (OK/Cancel), created fresh for each material and disposed on
close. It is modal: `BlockDialog.Launch()` and `Show()` both return only when it closes, and NX Open has no modeless
Block UI dialog nor any way to run one on another thread. So it cannot stay open beside the main dialog the way the C#
tool's WinForms window did; a side-by-side view means embedding the property blocks in the main dialog.

Launch it only from the button's update_cb. Launched from inside a tree callback (double-click, context menu), the
main dialog never regained control after it closed and NX had to be killed.
"""

# NX 2412's Python stubs declare instance methods without `self`, type enum members as int and give collections
# no __iter__; these rules would only report those stub defects here. Everything else is still checked.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportReturnType=false
# pyright: reportCallIssue=false, reportGeneralTypeIssues=false
# The Styler-generated base class is untyped: pyright infers its dialog attribute as None.
# pyright: reportOptionalMemberAccess=false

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

_log = logging.getLogger(__name__)

IMAGE_LABEL = "lbl_Image"
PROPERTY_TREE = "MaterialPropTree"


class _Popup(MaterialDisplay_UIBlock):
    def __init__(self, material: Material, text: UiText) -> None:
        self._material = material
        self._text = text
        self._shown = False
        super().__init__()  # generated: creates the dialog and registers its callbacks
        # The Styler generates no cancel callback. Cancel, Esc and the title bar's close come here, and always close.
        self.theDialog.AddCancelHandler(self.cancel_cb)

    def cancel_cb(self) -> int:
        return 0

    def dialogShown_cb(self) -> None:  # noqa: N802  (Styler name)
        """The block's contents exist only once the dialog is built, so columns and rows wait for this. It can fire
        more than once, and inserting a column twice throws."""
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
                image.Bitmap = existing_bitmap(material.image_path)  # NX reports a missing file in its own message box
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
        except Exception as ex:  # noqa: BLE001  (an NX failure must not escape into the calling tree callback)
            _log.warning("Material property window could not be opened: %s", ex)
            NxMessenger(self._text.title).show_error(
                self._text.property_window_failed(self._text.property_window_dlx_missing)
            )
        finally:
            if popup is not None:
                popup.Dispose()
