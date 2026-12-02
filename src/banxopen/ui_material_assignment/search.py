"""The material tree's search box: which materials and sheet metal rows a typed text matches. NX-free."""

from __future__ import annotations

from dataclasses import dataclass

from banxopen.materials import Material
from banxopen.sheetmetal import SheetMetalMaterialRow


@dataclass(frozen=True, slots=True)
class MaterialSearch:
    """Case-insensitive; every word must appear somewhere in the text searched, in any order. No words matches all."""

    words: tuple[str, ...] = ()

    @staticmethod
    def parse(text: str | None) -> MaterialSearch:
        return MaterialSearch(tuple((text or "").casefold().split()))

    @property
    def is_empty(self) -> bool:
        return not self.words

    def matches_material(self, material: Material) -> bool:
        """Name and description."""
        return self._matches(_material_text(material))

    def matches_row(self, material: Material, row: SheetMetalMaterialRow) -> bool:
        """The row's name and description, and its material's: a word naming the grade finds every row of it."""
        return self._matches(f"{_material_text(material)} {row.name} {row.describe()}")

    def _matches(self, text: str) -> bool:
        folded = text.casefold()
        return all(w in folded for w in self.words)


NO_SEARCH = MaterialSearch()


def _material_text(material: Material) -> str:
    return f"{material.name} {material.description or ''}"
