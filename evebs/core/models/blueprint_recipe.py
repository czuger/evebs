"""Entry in the manufacturing tree generated from the EVE static export."""

from typing import NotRequired, TypedDict

from evebs.core.models.recipe_material import RecipeMaterial


class BlueprintRecipe(TypedDict):
    """Required inputs and output quantity for one blueprint run."""

    name: str
    activity_type: NotRequired[str]
    manufacturing_level: int
    prod_qty: int
    chain: dict[str, RecipeMaterial]
