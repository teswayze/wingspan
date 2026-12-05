"""Shared helpers for the test suite: a scripted player and builders for small, deterministic game states."""
from __future__ import annotations

import itertools
import random
import typing as ty
from enum import Enum

from wingspan.bird import Bird, Habitat, NestType
from wingspan.board import BirdState, PlayerState
from wingspan.expansions.core import abilities
from wingspan.food import FoodDie, SumFoodCost
from wingspan.game import GameState
from wingspan.player import Player

Answer = str | Enum | Bird | ty.Callable[[str, list[str]], ty.Any]


class ScriptedPlayer(Player):
    """A player that answers every decision from a script, and fails loudly on anything unexpected.

    Each script entry is a string (or an Enum member / Bird, which is converted to its name) or a callable
    `(prompt, options) -> answer`. A decision with no script entry left raises, unless `default` is given.
    Every answer must be one of the offered options, so a test also checks that an option is on offer.

    `journal` can be shared between players to record the global order of decisions.
    """

    def __init__(self, *script: Answer, name: str = "P", default: ty.Callable[[str, list[str]], ty.Any] | None = None,
                 journal: list[tuple[str, str]] | None = None):
        self._name = name
        self.script = list(script)
        self.default = default
        self.journal = journal if journal is not None else []
        self.log: list[tuple[str, list[str]]] = []
        self.whispers: list[str] = []

    def name(self) -> str:
        return self._name

    def decide(self, prompt: str, options: list[str]) -> str:
        self.log.append((prompt, list(options)))
        self.journal.append((self._name, prompt))
        assert len(options) >= 2, f"{self._name} was asked {prompt!r} with only {options}"
        if self.script:
            answer = self.script.pop(0)
        elif self.default is not None:
            answer = self.default
        else:
            raise AssertionError(f"{self._name} has no scripted answer for {prompt!r} with options {options}")
        if callable(answer):
            answer = answer(prompt, options)
        answer = answer.name if isinstance(answer, (Enum, Bird)) else answer
        assert answer in options, f"{self._name} scripted {answer!r} for {prompt!r} but options were {options}"
        return answer

    def receive_whisper(self, message: str):
        self.whispers.append(message)

    @property
    def prompts(self) -> list[str]:
        return [prompt for prompt, _ in self.log]

    def assert_script_used(self):
        assert not self.script, f"{self._name} has unused scripted answers: {self.script}"


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------

_counter = itertools.count()


def make_bird(name: str | None = None, habitats=(Habitat.FOREST,), cost=None, points: int = 1,
              nest: NestType | None = NestType.BOWL, nest_size: int = 3, wingspan: int = 30, ability=None) -> Bird:
    return Bird(
        name=name if name is not None else f"BIRD-{next(_counter)}",
        habitats=list(habitats),
        food_cost=cost if cost is not None else SumFoodCost(),
        points=points,
        nest_type=nest,
        nest_size=nest_size,
        wingspan=wingspan,
        ability=ability if ability is not None else abilities.NoAbility(),
    )


def make_game(*players: Player, deck_size: int = 40) -> tuple[GameState, list[PlayerState]]:
    """A game with empty boards, empty hands, no food, and deterministic decks.

    Deck cards are named DECK-0, DECK-1, ... and are drawn in that order. The tray holds TRAY-0..2.
    The birdfeeder shows one die of each plain face.
    """
    game = GameState()
    game.bird_deck = [make_bird(f"DECK-{i}") for i in reversed(range(deck_size))]
    game.bird_tray = [make_bird(f"TRAY-{i}") for i in range(3)]
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT, FoodDie.FISH, FoodDie.MOUSE]
    game.end_of_round_goals = []
    game.player_states = [
        PlayerState(player=player, food=[], birds_in_hand=[], bonus_cards=[]) for player in players
    ]
    return game, game.player_states


def place(player_state: PlayerState, habitat: Habitat, bird: Bird | None = None, *, game: GameState | None = None,
          **state_kwargs) -> BirdState:
    """Put a bird straight onto a player's board (no costs, no triggers).

    If `game` is given and the bird has a pink power, it is registered with the game's trigger and made available,
    as if its owner had finished a turn since playing it.
    """
    bird = bird if bird is not None else make_bird(habitats=[habitat])
    bird_state = BirdState(bird=bird, **state_kwargs)
    player_state.board.rows[habitat].append(bird_state)
    if game is not None and bird.ability.ability_color() == abilities.AbilityColor.PINK:
        bird.ability.trigger(game).register(bird_state, player_state)
        bird_state.pink_available = True
    return bird_state


def fill_row(player_state: PlayerState, habitat: Habitat, count: int, **bird_kwargs) -> list[BirdState]:
    return [place(player_state, habitat, make_bird(habitats=[habitat], **bird_kwargs)) for _ in range(count)]


def egg_sink(player_state: PlayerState, habitat: Habitat = Habitat.WETLANDS, eggs: int = 0, size: int = 20) -> BirdState:
    """A bird with room for lots of eggs, so tests can pay and lay eggs without prompts."""
    return place(player_state, habitat, make_bird(habitats=[habitat], nest_size=size), eggs=eggs)


def hand(player_state: PlayerState, *birds: Bird | str) -> list[Bird]:
    added = [b if isinstance(b, Bird) else make_bird(b) for b in birds]
    player_state.birds_in_hand.extend(added)
    return added


def names(birds: ty.Iterable[Bird]) -> list[str]:
    return [bird.name for bird in birds]


# ---------------------------------------------------------------------------
# Probe abilities
# ---------------------------------------------------------------------------

class BrownNoop(abilities.Ability):
    """A brown power that does nothing; for birds that should be playable without any white-power prompt."""

    def description(self) -> str:
        return "WHEN ACTIVATED: nothing."

    def ability_color(self):
        return abilities.AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        pass


class Probe(BrownNoop):
    """A brown power that records that it ran (and on which bird), for ordering tests."""

    def __init__(self, label: str, record: list[str]):
        self.label = label
        self.record = record

    def activate(self, bird_state, player_state, game_state):
        self.record.append(self.label)


def force_rolls(monkeypatch, *faces: FoodDie):
    """Make the next dice rolls come out as the given faces, in order. Returns the iterator of unused rolls."""
    rolls = iter(faces)
    monkeypatch.setattr(random, "choice", lambda _options: next(rolls))
    return rolls
