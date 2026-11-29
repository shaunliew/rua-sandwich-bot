import json

import pytest
from pydantic import ValidationError

from sandwich_bot.settings import Settings


def base() -> dict:
    slots = {}
    for i, ingredient in enumerate(("bread", "patty", "lettuce", "tomato")):
        slots[ingredient] = {"A": (0.10 + 0.07 * i, 0.15), "B": (0.10 + 0.07 * i, -0.15)}
    return {
        "arm": "arm",
        "overview_camera": "sim_overview",
        "wrist_camera": "sim_wrist",
        "slots": slots,
        "plate_xy": (0.22, 0.0),
        "discard_xy": (0.15, 0.0),
        "plate_top_z_m": 0.005,
        "slot_surface_z_m": 0.02,
        "block_thickness_m": 0.01,
        "pick_z_offset_m": 0.0,
        "unstack_z_offset_m": 0.0,
        "jaw_yaw_radians": 0.0,
        "hover_height_m": 0.12,
        "grip_empty_threshold": 0.05,
        "move_speed_rad_s": 0.5,
    }


def test_settings_loads_valid_file(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(base()))
    from sandwich_bot.settings import load

    assert load(path).grip_open_min == 0.8


def test_settings_rejects_missing_slot():
    data = base()
    del data["slots"]["tomato"]["B"]
    with pytest.raises(ValidationError):
        Settings(**data)


def test_settings_rejects_close_positions():
    data = base()
    data["plate_xy"] = data["slots"]["bread"]["A"]
    with pytest.raises(ValidationError):
        Settings(**data)
    data = base()
    data["discard_xy"] = data["plate_xy"]
    with pytest.raises(ValidationError):
        Settings(**data)


def test_settings_rejects_nonpositive_speed_and_deadline():
    for field, value in (
        ("move_speed_rad_s", 0),
        ("layer_deadline_s", -1),
        ("order_deadline_s", 0),
        ("block_thickness_m", 0),
    ):
        data = base()
        data[field] = value
        with pytest.raises(ValidationError):
            Settings(**data)


def test_settings_rejects_hover_below_stack():
    data = base()
    data["hover_height_m"] = 0.03
    with pytest.raises(ValidationError):
        Settings(**data)


def test_layer_top_z_and_unstack_z():
    s = Settings(**base())
    assert s.layer_top_z(1) - s.layer_top_z(0) == pytest.approx(s.block_thickness_m)
    assert s.layer_top_z(0) == pytest.approx(0.005 + 0.005)
    assert s.unstack_z(1) == pytest.approx(0.010)
    assert s.unstack_z(3) == pytest.approx(0.030)
    assert s.pick_z() == pytest.approx(0.025)


def test_real_plate_overrides_and_per_ingredient_thickness():
    data = base()
    data["slot_pick_z_m"] = {"tomato": {"B": 0.031}}
    data["ingredient_thickness_m"] = {"bread": 0.014, "patty": 0.010, "tomato": 0.008}
    data["discard_release_z_m"] = 0.042
    s = Settings(**data)
    assert s.pick_z("tomato", "B") == pytest.approx(0.031)
    assert s.pick_z("tomato", "A") == pytest.approx(0.02 + 0.004)  # uses tomato thickness 0.008
    assert s.discard_release_z() == pytest.approx(0.042)
    # Stack [bread(14mm), patty(10mm)] -> placing tomato(8mm): 0.005 + 0.024 + 0.004 = 0.033
    assert s.layer_top_z(2, stack=("bread", "patty"), placing="tomato") == pytest.approx(0.033)
    # Unstack top of [bread(14mm), patty(10mm), tomato(8mm)]: 0.005 + 0.024 + 0.004 = 0.033
    assert s.unstack_z(3, stack=("bread", "patty", "tomato")) == pytest.approx(0.033)


def test_real_example_config_is_valid():
    from pathlib import Path

    from sandwich_bot.settings import load

    s = load(Path("config/real.example.json"))
    assert "plate" in s.scene_notes.lower()
    assert s.discard_release_z() == pytest.approx(0.032)


@pytest.mark.parametrize("field", ["default_approach", "plate_approach", "slot_approach"])
def test_zero_approach_rejected(field):
    data = base()
    data[field] = (0, 0, 0) if field != "slot_approach" else {"patty": {"A": (0, 0, 0)}}
    with pytest.raises(ValidationError, match="nonzero"):
        Settings(**data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("slot_pick_z_m", {"patty": {"A": 0.125}}),
        ("discard_release_z_m", 0.125),
        ("slot_surface_z_m", 0.12),
    ],
)
def test_hover_above_pick_and_discard(field, value):
    data = base()
    data[field] = value
    with pytest.raises(ValidationError, match="hover_height_m"):
        Settings(**data)


def test_single_slot_layout_loads():
    data = base()
    data["allow_single_slot"] = True
    for ingredient in ("patty", "lettuce", "tomato"):
        del data["slots"][ingredient]["B"]
    assert set(Settings(**data).slots["patty"]) == {"A"}


def test_missing_ingredient_requires_opt_in():
    data = base()
    del data["slots"]["tomato"]
    with pytest.raises(ValidationError):
        Settings(**data)
    data["allow_missing_ingredients"] = True
    assert "tomato" not in Settings(**data).slots


def test_missing_all_ingredients_is_rejected():
    data = base()
    data.update(slots={}, allow_missing_ingredients=True)
    with pytest.raises(ValidationError, match="at least one ingredient slot"):
        Settings(**data)
