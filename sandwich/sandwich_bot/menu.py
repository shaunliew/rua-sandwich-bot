"""Menu presets, ingredients and custom burger validation, bottom layer first."""

from collections.abc import Sequence

INGREDIENTS = ("bread", "patty", "lettuce", "tomato")
FILLINGS = ("patty", "lettuce", "tomato")
MAX_FILLINGS = 3

MENU: dict[str, tuple[str, ...]] = {
    "classic-burger": ("bread", "patty", "lettuce", "bread"),
    "tomato-burger": ("bread", "patty", "tomato", "bread"),
    "the-works": ("bread", "patty", "lettuce", "tomato", "bread"),
    "veggie": ("bread", "lettuce", "tomato", "bread"),
    "plain-burger": ("bread", "patty", "bread"),
}

DISPLAY_NAMES = {
    "classic-burger": "Classic Burger",
    "tomato-burger": "Tomato Burger",
    "the-works": "The Works",
    "veggie": "Veggie",
    "plain-burger": "Plain Burger",
}


def layers_for(item: str) -> tuple[str, ...]:
    return MENU[item]


def custom_layers(fillings: Sequence[str]) -> tuple[str, ...]:
    """Validate 1..MAX_FILLINGS fillings and wrap them in bottom + top bread."""
    cleaned = tuple(fillings)
    if not cleaned or len(cleaned) > MAX_FILLINGS:
        raise ValueError(f"choose 1 to {MAX_FILLINGS} fillings from {FILLINGS}")
    unknown = [f for f in cleaned if f not in FILLINGS]
    if unknown:
        raise ValueError(f"unknown fillings {unknown}; allowed: {FILLINGS}")
    return ("bread", *cleaned, "bread")
