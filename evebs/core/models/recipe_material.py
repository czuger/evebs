"""Data stored for one input in the manufacturing recipe tree."""

from __future__ import annotations

from typing import NotRequired, TypedDict


class RecipeMaterial(TypedDict):
    """Quantity and child requirements for one item in a recipe."""

    name: str
    quantity: int
    chain: NotRequired[dict[str, RecipeMaterial]]
