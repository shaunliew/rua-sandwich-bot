"""Table geometry, names and tuning for one setup (sim or real), loaded from JSON."""

import itertools
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sandwich_bot.menu import INGREDIENTS

Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]
XY = tuple[Finite, Finite]

MIN_SPACING_M = 0.06
SLOT_NAMES = ("A", "B")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    arm: str
    overview_camera: str
    wrist_camera: str
    slots: dict[str, dict[str, XY]]
    # Optional per-slot calibrated grasp Z (m). Overrides pick_z() for that slot so real
    # ingredients on plates, bowls or holders of different heights can each be taught directly.
    slot_pick_z_m: dict[str, dict[str, Finite]] = Field(default_factory=dict)
    # Optional per-slot approach vector (default "down"). Useful when elevated cup holders
    # require a radial/angled approach instead of straight down.
    default_approach: tuple[Finite, Finite, Finite] | None = None
    plate_approach: tuple[Finite, Finite, Finite] | None = None
    slot_approach: dict[str, dict[str, tuple[Finite, Finite, Finite]]] = Field(default_factory=dict)
    slot_yaw_radians: dict[str, dict[str, Finite]] = Field(default_factory=dict)
    allow_single_slot: bool = False
    allow_missing_ingredients: bool = False
    plate_xy: XY
    discard_xy: XY
    plate_top_z_m: Finite
    # Height the ingredients rest at in their slots (used when slot_pick_z_m has no override).
    slot_surface_z_m: Finite
    block_thickness_m: Positive
    # Optional per-ingredient thicknesses (m) for real food (e.g. thick bread vs thin tomato).
    ingredient_thickness_m: dict[str, Positive] = Field(default_factory=dict)
    pick_z_offset_m: Finite
    # Shallow grip offset when picking the top layer off a stack (keeps fingertips above the
    # layer underneath, unlike rail pickups which dip below the piece).
    unstack_z_offset_m: Finite = 0.0
    # World-frame shift from a block's centre to the tool point when gripping. Set to [0, 0]
    # when teaching real slots directly by hand with the calibration CLI.
    pick_xy_offset_m: XY = (0.0, 0.0)
    jaw_yaw_radians: Finite
    # Release this far above the stack: with a deep grip the fingertips reach below the block.
    place_clearance_m: Annotated[float, Field(ge=0, allow_inf_nan=False)] = 0.008
    # Optional explicit drop Z (m) above the discard plate/bowl (clears plate rims).
    discard_release_z_m: Finite | None = None
    hover_height_m: Positive
    grip_empty_threshold: Annotated[float, Field(ge=0, le=1)]
    grip_open_min: Annotated[float, Field(ge=0, le=1)] = 0.8
    move_speed_rad_s: Positive
    # The first lift from the folded rest pose trips the tracking guard at normal speed.
    home_speed_rad_s: Positive = 0.15
    layer_deadline_s: Positive = 120
    order_deadline_s: Positive = 240
    max_layers: Annotated[int, Field(gt=0)] = 5
    # Optional extra description of the physical table (e.g. plates, tape colors, food look)
    # injected into Gemini's prompt without touching code on event day.
    scene_notes: str = ""

    @model_validator(mode="after")
    def _check_layout(self) -> "Settings":
        for ingredient in INGREDIENTS:
            slot_keys = set(self.slots.get(ingredient, {}))
            if self.allow_missing_ingredients and not slot_keys:
                continue
            if self.allow_single_slot:
                if not slot_keys or not slot_keys.issubset(SLOT_NAMES):
                    raise ValueError(f"{ingredient} needs at least one slot in {SLOT_NAMES}")
            elif slot_keys != set(SLOT_NAMES):
                raise ValueError(f"{ingredient} needs exactly slots A and B")
        approaches = [app for slots in self.slot_approach.values() for app in slots.values()]
        for approach in (self.default_approach, self.plate_approach):
            if approach is not None:
                approaches.append(approach)
        if any(not any(app) for app in approaches):
            raise ValueError("approach vectors must be nonzero")
        if not any(self.slots.values()):
            raise ValueError("layout needs at least one ingredient slot")
        highest_pick = max(
            self.pick_z(ingredient, slot)
            for ingredient, slots in self.slots.items()
            for slot in slots
        )
        if self.hover_height_m <= max(highest_pick, self.discard_release_z()):
            raise ValueError("hover_height_m must be above every pickup and discard release")
        points = [xy for slots in self.slots.values() for xy in slots.values()]
        points.append(self.plate_xy)
        points.append(self.discard_xy)
        for a, b in itertools.combinations(points, 2):
            if math.dist(a, b) < MIN_SPACING_M:
                raise ValueError(f"positions {a} and {b} are closer than {MIN_SPACING_M} m")
        max_thickness = max([self.block_thickness_m, *self.ingredient_thickness_m.values()])
        tallest_release = (
            self.plate_top_z_m
            + (self.max_layers + 0.5) * max_thickness
            + self.pick_z_offset_m
            + self.place_clearance_m
        )
        if self.hover_height_m <= tallest_release:
            raise ValueError("hover_height_m must be above the highest stack")
        return self

    def thickness_of(self, ingredient: str | None = None) -> float:
        if ingredient and ingredient in self.ingredient_thickness_m:
            return self.ingredient_thickness_m[ingredient]
        return self.block_thickness_m

    def pick_z(self, ingredient: str | None = None, slot: str | None = None) -> float:
        if ingredient and slot:
            override = self.slot_pick_z_m.get(ingredient, {}).get(slot)
            if override is not None:
                return override
        thickness = self.thickness_of(ingredient)
        return self.slot_surface_z_m + thickness / 2 + self.pick_z_offset_m

    def stack_height_m(self, stack: Sequence[str]) -> float:
        return sum(self.thickness_of(item) for item in stack)

    def layer_top_z(
        self,
        n_layers_below: int,
        *,
        stack: Sequence[str] | None = None,
        placing: str | None = None,
    ) -> float:
        if stack is not None:
            below_m = self.stack_height_m(stack)
            next_m = self.thickness_of(placing)
            return self.plate_top_z_m + below_m + 0.5 * next_m + self.pick_z_offset_m
        return (
            self.plate_top_z_m
            + (n_layers_below + 0.5) * self.block_thickness_m
            + self.pick_z_offset_m
        )

    def unstack_z(self, stack_height: int, *, stack: Sequence[str] | None = None) -> float:
        """Tool Z to grip the top piece of a stack of `stack_height` layers (>= 1)."""
        if stack:
            below_m = self.stack_height_m(stack[:-1])
            top_m = self.thickness_of(stack[-1])
            return self.plate_top_z_m + below_m + 0.5 * top_m + self.unstack_z_offset_m
        return (
            self.plate_top_z_m
            + (stack_height - 0.5) * self.block_thickness_m
            + self.unstack_z_offset_m
        )

    def discard_release_z(self) -> float:
        if self.discard_release_z_m is not None:
            return self.discard_release_z_m
        return self.plate_top_z_m + self.block_thickness_m + self.place_clearance_m


def load(path: Path) -> Settings:
    return Settings.model_validate_json(Path(path).read_text())
