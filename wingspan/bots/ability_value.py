"""What a bird's power is worth, expressed as the same resources the position-value model understands.

`ability_effect(ability, situation)` says what activating a power would do right now: points scored on the spot (an
egg, a tucked card, a cached food are each a point), plus changes to the model's resources (food, cards in hand, eggs,
nest space...). The bot then asks the model what that is worth, so a power competes with every other thing the bot
could do in the same currency.

A few things are approximated:
  * Dice and the deck are not known, so hunts are worth their success chance in points.
  * Powers that help every player (all players draw...) say what the opponents get too, and are worth the difference,
    each side judged from its own position.
  * Which card to tuck, which food to gain and which bird to lay on are not valued, so they don't change a power's worth.
  * The feeder is taken as it is now, not as the action in progress will leave it.

Powers this module has never heard of are worth nothing, so the bot never goes out of its way to use them.
"""

from __future__ import annotations

import dataclasses
import functools
import typing as ty
from dataclasses import dataclass, field

from wingspan.ability import Ability
from wingspan.bird import Bird, Habitat, NestType
from wingspan.board import BirdState
from wingspan.expansions.core import BIRDS, abilities
from wingspan.food import Food, FoodDie
from wingspan.position_value.features import HABITAT_FEATURE, Resources, is_repeating_power

if ty.TYPE_CHECKING:
    from wingspan.game import PlayerView


@dataclass
class Effect:
    """What an action does for the player: points now, and changes to the model's resources.

    What each opponent gets too, if it helps them (`rival_*`; an opponent who couldn't take it, say with no nest space for an egg, gets nothing). If there are choices, `alternatives` lists the other
    effects the player could pick instead.
    """

    points: float = 0.0
    changes: dict[str, int] = field(default_factory=dict)
    rival_points: float = 0.0
    rival_changes: dict[str, int] = field(default_factory=dict)
    alternatives: list[Effect] = field(default_factory=list)

    def __add__(self, other: Effect) -> Effect:
        changes = dict(self.changes)
        for name, amount in other.changes.items():
            changes[name] = changes.get(name, 0) + amount
        return Effect(self.points + other.points, changes)  # (sums are only used for effects without rivals)


@dataclass
class Situation:
    """Where a power is being considered: the player's view, the resources they'd have at that moment, and the bird.

    `bird_state` is None for a bird that is only about to be played (white powers are judged before it is placed).
    """

    view: PlayerView
    resources: Resources
    bird: Bird
    bird_state: BirdState | None
    habitat: Habitat

    @property
    def player_state(self):
        return self.view.own_player_state

    def birds_with_room(self, nest_types: ty.Iterable[NestType], *, excluding: BirdState | None = None) -> int:
        """How many of the player's birds could take an egg, among birds with these nests (star nests fit any)"""
        return sum(
            bs.bird.nest_type in (*nest_types, NestType.STAR) and bs.eggs < bs.bird.nest_size and bs is not excluding
            for bs in self.player_state.board.all_birds()
        )

    @property
    def room_here(self) -> bool:
        """Room for an egg on the bird itself (a bird not yet placed has an empty nest)"""
        return self.bird_state is None or self.bird_state.eggs < self.bird.nest_size


def _lay_eggs(count: int, room: int) -> Effect:
    eggs = min(count, room)
    return Effect(points=eggs, changes={"eggs": eggs, "free_nest_space": -eggs}) if eggs > 0 else Effect()


def _food(count: int = 1) -> Effect:
    return Effect(changes={"food": count})


def _cards(count: int = 1) -> Effect:
    return Effect(changes={"hand": count})


def _tuck(situation: Situation) -> Effect:
    """Tuck a card from hand (a point), or nothing at all if there is none"""
    return Effect(points=1, changes={"hand": -1}) if situation.resources.hand > 0 else Effect()


# ---------------------------------------------------------------------------


@functools.cache
def _share_of_birds_narrower_than(wingspan_limit: int) -> float:
    return sum(bird.wingspan < wingspan_limit for bird in BIRDS) / len(BIRDS)


def hunt_chance(food: Food, dice_in_feeder: int) -> float:
    """Chance that rolling every die outside the feeder shows `food`"""
    per_die = sum(face.meets_restriction([food]) for face in FoodDie) / len(FoodDie)
    return 1 - (1 - per_die) ** (5 - dice_in_feeder)


def _repeat(ability: abilities.RepeatBrownPower, situation: Situation) -> Effect:
    row = situation.player_state.board.rows[situation.habitat]
    options = []
    for bird_state in row:
        other = bird_state.bird.ability
        if bird_state is situation.bird_state or not ability.can_repeat(other):
            continue
        options.append(
            ability_effect(other, dataclasses.replace(situation, bird=bird_state.bird, bird_state=bird_state))
        )
    return Effect(alternatives=options)


def _move(situation: Situation) -> Effect:
    board = situation.player_state.board
    if situation.bird_state is None or board.rows[situation.habitat][-1] is not situation.bird_state:
        return Effect()
    here = HABITAT_FEATURE[situation.habitat]
    return Effect(
        alternatives=[
            Effect(changes={here: -1, HABITAT_FEATURE[habitat]: 1})
            for habitat in Habitat
            if habitat != situation.habitat and len(board.rows[habitat]) < 5
        ]
    )


def _smallest(habitat: Habitat, situation: Situation) -> Effect:
    mine = len(situation.player_state.board.rows[habitat])
    theirs = [len(other.board.rows[habitat]) for other in situation.view.other_player_states]
    benefit = (_food() if habitat == Habitat.FOREST else _cards()).changes
    smallest = min([mine, *theirs])
    if mine > smallest:
        return Effect(rival_changes=benefit)  # only the opponents gain
    return Effect(changes=benefit, rival_changes=benefit if smallest in theirs else {})


def play_effect(player_state, bird: Bird, habitat: Habitat, birds_in_habitat: int) -> Effect:
    """What playing a bird does (not counting its white power): its points less the eggs it costs, the food it uses..."""
    egg_cost = (birds_in_habitat >= 1) + (birds_in_habitat >= 3)
    return Effect(
        points=bird.points - egg_cost,
        changes={
            "food": -bird.food_cost.num_food_paid(player_state.food),
            "hand": -1,
            "eggs": -egg_cost,
            "free_nest_space": bird.nest_size + egg_cost,
            "brown_or_pink_birds": int(is_repeating_power(bird)),
            HABITAT_FEATURE[habitat]: 1,
        },
    )


def _play_another(situation: Situation) -> Effect:
    player_state = situation.player_state
    habitat = situation.habitat
    row_size = len(player_state.board.rows[habitat]) + (situation.bird_state is None)
    options = []
    for bird in player_state.birds_in_hand:
        if bird is situation.bird or habitat not in bird.habitats or row_size >= 5:
            continue
        effect = play_effect(player_state, bird, habitat, row_size)
        resources = situation.resources
        if (
            bird.food_cost.can_pay(player_state.food)
            and resources.food + effect.changes["food"] >= 0
            and resources.eggs + effect.changes["eggs"] >= 0
        ):
            options.append(effect)
    return Effect(alternatives=options)


def ability_effect(ability: Ability, situation: Situation) -> Effect:
    """What activating `ability` would do for the player at `situation`; nothing at all if it can't do anything"""
    resources = situation.resources
    view = situation.view
    feeder = view.birdfeeder
    others = view.other_player_states
    room = resources.free_nest_space

    # Eggs
    if isinstance(ability, abilities.LayEggOnAnyBird):
        return _lay_eggs(1, room)
    if isinstance(ability, abilities.LayEggOnThisBird):
        return _lay_eggs(1, room if situation.room_here else 0)
    if isinstance(ability, abilities.AllPlayersLayOnNest):
        theirs = any(
            bs.bird.nest_type in (ability.nest_type, NestType.STAR) and bs.eggs < bs.bird.nest_size
            for other in others
            for bs in other.board.all_birds()
        )
        effect = _lay_eggs(2, min(room, situation.birds_with_room([ability.nest_type])))
        rival = {"eggs": 1, "free_nest_space": -1} if theirs else {}
        return Effect(effect.points, effect.changes, rival_points=1 if theirs else 0, rival_changes=rival)
    if isinstance(ability, abilities.LayOnTypedNests):
        count = situation.birds_with_room([ability.nest_type]) + (
            situation.bird_state is None and situation.bird.nest_type in (ability.nest_type, NestType.STAR)
        )
        return _lay_eggs(count, min(count, room))

    # Tucking
    if isinstance(ability, abilities.TuckAndDraw):
        return Effect(points=1) if resources.hand > 0 else Effect()
    if isinstance(ability, abilities.DiscardFoodTuckTwo):
        has_it = ability.food in situation.player_state.food and resources.food > 0
        return Effect(points=2, changes={"food": -1}) if has_it else Effect()
    if isinstance(ability, abilities.TuckAndLayEggOnThis):
        tuck = _tuck(situation)
        return tuck + _lay_eggs(1, room if situation.room_here else 0) if tuck.points else Effect()
    if isinstance(ability, abilities.TuckAndLayEggOnAnyBird):
        tuck = _tuck(situation)
        return tuck + _lay_eggs(1, room) if tuck.points else Effect()
    if isinstance(ability, abilities.TuckThenGain):
        tuck = _tuck(situation)
        return tuck + _food() if tuck.points else Effect()
    if isinstance(ability, abilities.OtherPlaysBirdTuck):
        return _tuck(situation)

    # Predators
    if isinstance(ability, abilities.HuntForFood):
        return Effect(points=hunt_chance(ability.food, len(feeder.dice)))
    if isinstance(ability, abilities.HuntForBird):
        return Effect(points=_share_of_birds_narrower_than(ability.wingspan_limit))

    # Food
    if isinstance(ability, abilities.GainFoodIfAvailable):
        if not feeder.can_gain(ability.restriction):
            return Effect()
        gain = _food()
        return Effect(changes=gain.changes, alternatives=[Effect(points=1)] if ability.option_to_cache else [])
    if isinstance(ability, abilities.EatEggs):
        others_eggs = resources.eggs - (situation.bird_state.eggs if situation.bird_state else 0)
        if others_eggs <= 0:
            return Effect()
        return Effect(points=-1, changes={"eggs": -1, "free_nest_space": 1, "food": ability.num_food_gained})
    if isinstance(ability, abilities.BirdfeederDraft):
        return Effect(changes={"food": 1}, rival_changes={"food": 1}) if feeder.can_gain(None) else Effect()
    if isinstance(ability, abilities.CacheFromSupply):
        return Effect(points=1)
    if isinstance(ability, abilities.GainFromSupply):
        return _food()
    if isinstance(ability, abilities.AllPlayersGainFromSupply):
        return Effect(changes={"food": 1}, rival_changes={"food": 1})
    if isinstance(ability, abilities.GainThreeFromSupply):
        return _food(3)
    if isinstance(ability, abilities.GainAllFromFeeder):
        return _food(sum(die.meets_restriction([ability.food]) for die in feeder.dice))
    if isinstance(ability, abilities.TradeFood):
        return Effect()
    if isinstance(ability, abilities.Scavenge):
        return _food() if feeder.can_gain(None) else Effect()
    if isinstance(ability, abilities.OtherPlaysBirdGainFood):
        return _food()
    if isinstance(ability, abilities.OtherGainsFoodCache):
        return Effect(points=1)

    # Cards
    if isinstance(ability, abilities.AllPlayersDraw):
        return Effect(changes={"hand": 1}, rival_changes={"hand": 1})
    if isinstance(ability, abilities.DrawOne):
        return _cards()
    if isinstance(ability, abilities.DiscardEggDrawTwo):
        if resources.eggs == 0:
            return Effect()
        return Effect(points=-1, changes={"eggs": -1, "free_nest_space": 1, "hand": 2})
    if isinstance(ability, abilities.DrawThenDiscardAtEnd):
        return _cards(ability.num_drawn - 1)
    if isinstance(ability, abilities.DrawTwo):
        return _cards(2)
    if isinstance(ability, abilities.DrawAllFromTray):
        return _cards(len(view.bird_tray))
    if isinstance(ability, abilities.BirdCardDraft):
        return Effect(changes={"hand": 2}, rival_changes={"hand": 1})  # the first pick and the card left over
    if isinstance(ability, abilities.DrawTwoBonusKeepOne):
        return Effect(changes={"bonus_cards": 1})

    # Other
    if isinstance(ability, abilities.BenefitForSmallest):
        return _smallest(ability.habitat, situation)
    if isinstance(ability, abilities.MoveIfRightmost):
        return _move(situation)
    if isinstance(ability, abilities.RepeatBrownPower):
        return _repeat(ability, situation)
    if isinstance(ability, abilities.PlayAdditionalBird):
        return _play_another(situation)
    if isinstance(ability, abilities.BroodParasite):
        return _lay_eggs(1, min(room, situation.birds_with_room([ability.nest_type], excluding=situation.bird_state)))
    return Effect()
