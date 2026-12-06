"""Plain-ASCII rendering of game objects for the terminal."""

from __future__ import annotations

import textwrap
import typing as ty

from wingspan.ability import AbilityColor, AbilityType
from wingspan.bird import Bird
from wingspan.board import BirdState

DEFAULT_CARD_WIDTH = 40


def _fit(text: str, width: int) -> str:
    """Pad `text` to exactly `width` characters, truncating with '...' if it is too long."""
    if len(text) > width:
        text = text[: width - 3] + "..." if width >= 3 else text[:width]
    return text.ljust(width)


def _left_right(left: str, right: str, width: int) -> str:
    """Put `left` at the left edge and `right` at the right edge of a line `width` wide."""
    room = width - len(right) - 1
    return _fit(left, room) + " " + right


def _power_label(bird: Bird) -> str:
    ability = bird.ability
    color = ability.ability_color()
    label = color.name
    if ability.ability_type() == AbilityType.FLOCK:
        label += ", FLOCK"
    elif ability.ability_type() == AbilityType.HUNT:
        label += ", HUNT"
    return label


def render_bird(bird: Bird, bird_state: BirdState | None = None, width: int = DEFAULT_CARD_WIDTH) -> list[str]:
    """Draw a bird card as a list of equal-width lines.

    Pass the bird's `BirdState` to also show what is on it: eggs, cached food, tucked cards and, for pink powers,
    whether the power is ready to use.

        +------------------------------------------+
        | ACORN WOODPECKER                   5 pts |
        | FOREST                              46cm |
        +------------------------------------------+
        | Cost: SEED+SEED+SEED                     |
        | Nest: CAVITY, holds 4                    |
        +------------------------------------------+
        | WHEN ACTIVATED [BROWN]                   |
        | Gain 1 SEED from the birdfeeder, if      |
        | available. You may cache it on this      |
        | bird.                                    |
        +------------------------------------------+
    """
    assert width >= 30, "A card needs at least 30 columns"
    inner = width - 4  # "| " on the left and " |" on the right
    border = "+" + "-" * (width - 2) + "+"

    def row(text: str = "") -> str:
        return "| " + _fit(text, inner) + " |"

    lines = [
        border,
        row(_left_right(bird.name, f"{bird.points} pts", inner)),
        row(_left_right("/".join(h.name for h in bird.habitats), f"{bird.wingspan}cm", inner)),
        border,
    ]

    cost = bird.food_cost.description() or "free"
    lines.append(row(f"Cost: {cost}"))
    if bird.nest_type is None:
        lines.append(row("Nest: none"))
    elif bird_state is None:
        lines.append(row(f"Nest: {bird.nest_type.name}, holds {bird.nest_size}"))
    else:
        slots = "".join("[o]" if i < bird_state.eggs else "[ ]" for i in range(bird.nest_size))
        lines.append(row(f"Nest: {bird.nest_type.name} {slots}"))
    lines.append(border)

    description = bird.ability.description()
    if description:
        # Descriptions look like "WHEN ACTIVATED: Gain 1 ..."; show the trigger as a heading, then the effect
        trigger, _, effect = description.partition(": ")
        if not effect:
            trigger, effect = "", description
        heading = f"{trigger} [{_power_label(bird)}]" if trigger else f"[{_power_label(bird)}]"
        lines.append(row(heading))
        for line in textwrap.wrap(effect, inner, break_long_words=True) or [""]:
            lines.append(row(line))
    else:
        lines.append(row("No power"))

    if bird_state is not None:
        notes = []
        if bird_state.cached_food:
            notes.append(f"{bird_state.cached_food} cached")
        if bird_state.tucked_cards:
            notes.append(f"{bird_state.tucked_cards} tucked")
        if bird.ability.ability_color() == AbilityColor.PINK:
            notes.append("power ready" if bird_state.pink_available else "power used")
        lines.append(border)
        for line in textwrap.wrap(", ".join(notes), inner) if notes else ["(nothing on this bird)"]:
            lines.append(row(line))

    lines.append(border)
    return lines


def side_by_side(blocks: ty.Sequence[ty.Sequence[str]], gap: int = 2, max_width: int | None = None) -> str:
    """Lay out several rendered blocks (such as bird cards) next to each other, wrapping onto new rows.

    Blocks may differ in height; shorter ones are padded with blank space. If `max_width` is given, a new row
    of blocks is started whenever the next block would not fit.
    """
    rows: list[list[ty.Sequence[str]]] = []
    used = 0
    for block in blocks:
        block_width = max((len(line) for line in block), default=0)
        if not rows or (max_width is not None and used + gap + block_width > max_width):
            rows.append([])
            used = 0
        used += block_width + (gap if rows[-1] else 0)
        rows[-1].append(block)

    output = []
    for row_blocks in rows:
        height = max(len(block) for block in row_blocks)
        widths = [max((len(line) for line in block), default=0) for block in row_blocks]
        for i in range(height):
            cells = [(block[i] if i < len(block) else "").ljust(w) for block, w in zip(row_blocks, widths)]
            output.append((" " * gap).join(cells).rstrip())
    return "\n".join(output)
