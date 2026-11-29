import pytest

from sandwich_bot.menu import FILLINGS, INGREDIENTS, MENU, custom_layers, layers_for


def test_menu_layers():
    assert INGREDIENTS == ("bread", "patty", "lettuce", "tomato")
    assert FILLINGS == ("patty", "lettuce", "tomato")
    assert layers_for("classic-burger") == ("bread", "patty", "lettuce", "bread")
    assert layers_for("tomato-burger") == ("bread", "patty", "tomato", "bread")
    assert layers_for("the-works") == ("bread", "patty", "lettuce", "tomato", "bread")
    assert layers_for("veggie") == ("bread", "lettuce", "tomato", "bread")
    assert layers_for("plain-burger") == ("bread", "patty", "bread")
    for item in MENU:
        assert all(layer in INGREDIENTS for layer in layers_for(item))
    with pytest.raises(KeyError):
        layers_for("pizza")


def test_custom_layers_validation():
    assert custom_layers(["patty", "tomato"]) == ("bread", "patty", "tomato", "bread")
    with pytest.raises(ValueError):
        custom_layers([])
    with pytest.raises(ValueError):
        custom_layers(["patty", "lettuce", "tomato", "patty"])
    with pytest.raises(ValueError):
        custom_layers(["cheese"])
