"""`Ability.can_activate`: powers that could not do anything are never offered to the player."""

import random

import pytest
from support import BrownNoop, ScriptedPlayer, egg_sink, fill_row, hand, make_bird, make_game, place

from wingspan.ability import Ability, AbilityColor, Trigger
from wingspan.bird import Habitat, NestType
from wingspan.board import BirdState
from wingspan.bonus import BonusCard
from wingspan.bots.random import RandomBot
from wingspan.expansions.core import BIRDS, BONUS_CARDS
from wingspan.expansions.core import abilities as ab
from wingspan.food import Food, FoodDie, SumFoodCost
from wingspan.player import Player

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS
W, S, FR, FI, M = Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE
BOWL, CAVITY, STAR = NestType.BOWL, NestType.CAVITY, NestType.STAR


class Card(BonusCard):
    def __init__(self, label="CARD"):
        self.label = label

    @property
    def name(self):
        return self.label

    def description(self):
        return self.label

    def score(self, player_state):
        return 0


def scene(num_players=1):
    players = [ScriptedPlayer(name=f"P{i}") for i in range(num_players)]
    game, states = make_game(*players)
    return game, states


def host(state, ability, habitat=F, **state_kwargs) -> BirdState:
    """The bird carrying the power. It has no nest, so it never counts as room for eggs."""
    bird = make_bird(habitats=[habitat], nest=None, nest_size=0, ability=ability)
    return place(state, habitat, bird, **state_kwargs)


def can(ability, game, state, bird_state=None) -> bool:
    bird_state = bird_state or host(state, ability)
    return ability.can_activate(bird_state, state, game)


# ---------------------------------------------------------------------------
# The base class and NoAbility
# ---------------------------------------------------------------------------


def test_a_power_can_be_activated_by_default():
    class Anything(Ability):
        def description(self):
            return ""

        def ability_color(self):
            return AbilityColor.BROWN

        def activate(self, bird_state, player_state, game_state):
            pass

    game, [state] = scene()
    assert can(Anything(), game, state)


def test_no_ability_can_never_be_activated():
    game, [state] = scene()
    state.food, state.birds_in_hand = [W, S], hand(state, "A", "B")
    assert not can(ab.NoAbility(), game, state)


# ---------------------------------------------------------------------------
# Eggs
# ---------------------------------------------------------------------------


def test_lay_on_any_bird_needs_a_bird_with_room():
    game, [state] = scene()
    assert not can(ab.LayEggOnAnyBird(), game, state)  # nobody has a nest
    full = place(state, F, make_bird(nest_size=2), eggs=2)
    assert not can(ab.LayEggOnAnyBird(), game, state)
    full.eggs = 1
    assert can(ab.LayEggOnAnyBird(), game, state)


def test_lay_on_this_bird_needs_room_on_this_bird_specifically():
    game, [state] = scene()
    egg_sink(state)  # room elsewhere does not help
    full = place(state, F, make_bird(nest_size=1, ability=ab.LayEggOnThisBird()), eggs=1)
    assert not can(ab.LayEggOnThisBird(), game, state, full)
    full.eggs = 0
    assert can(ab.LayEggOnThisBird(), game, state, full)


@pytest.mark.parametrize(
    "ability",
    [ab.AllPlayersLayOnNest(BOWL), ab.BroodParasite(BOWL), ab.LayOnTypedNests(BOWL)],
    ids=lambda a: type(a).__name__,
)
def test_nest_typed_egg_powers_need_a_matching_nest_with_room(ability):
    game, [state] = scene()
    host_state = host(state, ability)
    place(state, F, make_bird(nest=CAVITY, nest_size=3))  # wrong type of nest
    place(state, F, make_bird(nest=BOWL, nest_size=1), eggs=1)  # right type, full
    assert not ability.can_activate(host_state, state, game)
    place(state, G, make_bird(nest=STAR, nest_size=2))  # star nests count as every type
    assert ability.can_activate(host_state, state, game)


def test_brood_parasite_cannot_lay_on_itself():
    game, [state] = scene()
    parasite = ab.BroodParasite(BOWL)
    own = place(state, F, make_bird(nest=BOWL, nest_size=3, ability=parasite))
    assert not parasite.can_activate(own, state, game)
    place(state, F, make_bird(nest=BOWL, nest_size=3))
    assert parasite.can_activate(own, state, game)


def test_all_players_lay_is_worth_activating_if_only_another_player_has_room():
    game, [mine, theirs] = scene(2)
    ability = ab.AllPlayersLayOnNest(BOWL)
    host_state = host(mine, ability)
    assert not ability.can_activate(host_state, mine, game)
    place(theirs, F, make_bird(nest=BOWL, nest_size=2))
    assert ability.can_activate(host_state, mine, game)


def test_eat_eggs_needs_an_egg_on_another_bird():
    game, [state] = scene()
    ability = ab.EatEggs(2)
    eater = place(state, F, make_bird(nest_size=3, ability=ability), eggs=2)
    assert not ability.can_activate(eater, state, game)  # its own eggs do not count
    place(state, G, make_bird(nest_size=3), eggs=0)
    assert not ability.can_activate(eater, state, game)
    place(state, G, make_bird(nest_size=3), eggs=1)
    assert ability.can_activate(eater, state, game)


def test_discard_egg_draw_two_needs_any_egg():
    game, [state] = scene()
    ability = ab.DiscardEggDrawTwo()
    bird_state = place(state, F, make_bird(nest_size=3, ability=ability))
    assert not ability.can_activate(bird_state, state, game)
    bird_state.eggs = 1
    assert ability.can_activate(bird_state, state, game)


# ---------------------------------------------------------------------------
# Tucking and drawing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ability",
    [
        ab.TuckAndDraw(),
        ab.TuckAndLayEggOnThis(),
        ab.TuckAndLayEggOnAnyBird(),
        ab.TuckThenGain([W]),
        ab.TuckThenGain([W, S]),
        ab.OtherPlaysBirdTuck(F),
    ],
    ids=lambda a: type(a).__name__,
)
def test_tucking_from_hand_needs_a_card_in_hand(ability):
    game, [state] = scene()
    bird_state = host(state, ability)
    egg_sink(state)  # eggs are not the problem
    assert not ability.can_activate(bird_state, state, game)
    hand(state, "CARD")
    assert ability.can_activate(bird_state, state, game)


def test_tucking_from_hand_is_still_worth_it_when_the_follow_up_egg_has_no_room():
    game, [state] = scene()
    ability = ab.TuckAndLayEggOnThis()
    full = place(state, F, make_bird(nest_size=1, ability=ability), eggs=1)
    hand(state, "CARD")
    assert ability.can_activate(full, state, game)


def test_discard_food_tuck_two_needs_that_food():
    game, [state] = scene()
    ability = ab.DiscardFoodTuckTwo(S)
    bird_state = host(state, ability)
    state.food = [W, FR]
    assert not ability.can_activate(bird_state, state, game)
    state.food.append(S)
    assert ability.can_activate(bird_state, state, game)


def test_trade_food_needs_some_food():
    game, [state] = scene()
    assert not can(ab.TradeFood(), game, state)
    state.food = [W]
    assert can(ab.TradeFood(), game, state)


def test_draw_all_from_tray_needs_a_card_in_the_tray():
    game, [state] = scene()
    ability = ab.DrawAllFromTray()
    bird_state = host(state, ability, G)
    assert ability.can_activate(bird_state, state, game)
    game.bird_tray = []
    assert not ability.can_activate(bird_state, state, game)


# ---------------------------------------------------------------------------
# Food
# ---------------------------------------------------------------------------


def test_hunting_for_food_needs_a_die_outside_the_feeder():
    game, [state] = scene()
    ability = ab.HuntForFood(FI)
    bird_state = host(state, ability)
    game.birdfeeder.dice = [FoodDie.WORM] * 5
    assert not ability.can_activate(bird_state, state, game)
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    assert ability.can_activate(bird_state, state, game)


def test_gain_from_the_feeder_without_a_restriction_is_always_possible():
    game, [state] = scene()
    assert can(ab.GainFoodIfAvailable(None, False), game, state)


def test_gain_from_the_feeder_needs_a_matching_die():
    game, [state] = scene()
    ability = ab.GainFoodIfAvailable([FI], False)
    bird_state = host(state, ability)
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT, FoodDie.MOUSE, FoodDie.MOUSE]
    assert not ability.can_activate(bird_state, state, game)
    game.birdfeeder.dice[0] = FoodDie.FISH
    assert ability.can_activate(bird_state, state, game)


def test_gain_from_the_feeder_counts_the_fish_side_of_a_two_food_die():
    game, [state] = scene()
    ability = ab.GainFoodIfAvailable([S], False)
    bird_state = host(state, ability)
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.FRUIT, FoodDie.FRUIT, FoodDie.MOUSE, FoodDie.MOUSE]
    assert not ability.can_activate(bird_state, state, game)
    game.birdfeeder.dice[0] = FoodDie.WORM_OR_SEED
    assert ability.can_activate(bird_state, state, game)


def test_gain_from_the_feeder_can_reroll_when_all_dice_match():
    game, [state] = scene()
    ability = ab.GainFoodIfAvailable([FI], False)
    bird_state = host(state, ability)
    game.birdfeeder.dice = [FoodDie.WORM] * 5  # nothing matches, but the feeder gets rerolled for free
    assert ability.can_activate(bird_state, state, game)


def test_gain_all_from_the_feeder_needs_a_matching_die_or_a_reroll():
    game, [state] = scene()
    ability = ab.GainAllFromFeeder(FI)
    bird_state = host(state, ability)
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT, FoodDie.MOUSE, FoodDie.MOUSE]
    assert not ability.can_activate(bird_state, state, game)
    game.birdfeeder.dice[1] = FoodDie.FISH
    assert ability.can_activate(bird_state, state, game)
    game.birdfeeder.dice = [FoodDie.WORM] * 5
    assert ability.can_activate(bird_state, state, game)


def test_checking_the_birdfeeder_does_not_change_it():
    game, _ = scene()
    before = list(game.birdfeeder.dice)
    game.birdfeeder.can_gain([FI])
    assert game.birdfeeder.dice == before


# ---------------------------------------------------------------------------
# Other powers
# ---------------------------------------------------------------------------


def test_move_if_rightmost_needs_to_be_rightmost_with_somewhere_to_go():
    game, [state] = scene()
    ability = ab.MoveIfRightmost()
    left = place(state, F, make_bird(habitats=[F, G], ability=ability))
    right = place(state, F, make_bird(habitats=[F, G], ability=ability))
    assert not ability.can_activate(left, state, game)
    assert ability.can_activate(right, state, game)


def test_move_if_rightmost_needs_a_habitat_with_room():
    game, [state] = scene()
    ability = ab.MoveIfRightmost()
    mover = place(state, F, make_bird(habitats=[F, G], ability=ability))
    fill_row(state, G, 5)
    fill_row(state, WET, 5)
    assert not ability.can_activate(mover, state, game)
    state.board.rows[WET].pop()
    assert ability.can_activate(mover, state, game)


def test_play_additional_bird_needs_an_affordable_bird_for_the_habitat():
    game, [state] = scene()
    ability = ab.PlayAdditionalBird()
    player = place(state, G, make_bird(habitats=[G], ability=ability))
    egg_sink(state, WET, eggs=5)  # pays the egg cost of a second grassland bird
    assert not ability.can_activate(player, state, game)  # empty hand
    hand(state, make_bird(habitats=[F]))
    assert not ability.can_activate(player, state, game)  # wrong habitat
    hand(state, make_bird(habitats=[G], cost=SumFoodCost(FI)))
    assert not ability.can_activate(player, state, game)  # cannot pay the food
    state.food = [FI]
    assert ability.can_activate(player, state, game)


def test_play_additional_bird_needs_an_egg_to_pay_for_the_second_bird():
    game, [state] = scene()
    ability = ab.PlayAdditionalBird()
    player = place(state, F, make_bird(ability=ability))
    hand(state, make_bird(habitats=[F]))  # a second forest bird costs an egg
    assert not ability.can_activate(player, state, game)
    player.eggs = 1
    assert ability.can_activate(player, state, game)


def test_play_additional_bird_needs_room_in_the_habitat():
    game, [state] = scene()
    ability = ab.PlayAdditionalBird()
    player = place(state, G, make_bird(habitats=[G], ability=ability))
    fill_row(state, G, 4)
    egg_sink(state, WET, eggs=5)
    hand(state, make_bird(habitats=[G]))
    assert not ability.can_activate(player, state, game)  # five birds already
    state.board.rows[G].pop()
    assert ability.can_activate(player, state, game)


@pytest.mark.parametrize(
    "ability",
    [
        ab.BirdfeederDraft(),
        ab.CacheFromSupply(S),
        ab.GainFromSupply(S),
        ab.AllPlayersGainFromSupply(S),
        ab.AllPlayersDraw(),
        ab.DrawOne(),
        ab.DrawThenDiscardAtEnd(2),
        ab.BenefitForSmallest(F),
        ab.HuntForBird(50),
        ab.GainThreeFromSupply(S),
        ab.BirdCardDraft(),
        ab.DrawTwo(),
        ab.Scavenge(),
        ab.OtherPlaysBirdGainFood(F, S),
        ab.OtherGainsFoodCache(S),
    ],
    ids=lambda a: type(a).__name__,
)
def test_powers_that_use_the_supply_or_the_deck_can_always_be_activated(ability):
    game, [state] = scene()
    assert can(ability, game, state)


# ---------------------------------------------------------------------------
# Repeating a power
# ---------------------------------------------------------------------------


def test_repeat_needs_another_power_in_the_habitat_that_can_be_activated():
    game, [state] = scene()
    ability = ab.RepeatBrownPower(hunt_only=False)
    repeater = host(state, ability)
    assert not ability.can_activate(repeater, state, game)  # alone
    stuck = place(state, F, make_bird(ability=ab.TuckAndDraw()))
    assert not ability.can_activate(repeater, state, game)  # empty hand: that power could do nothing
    hand(state, "CARD")
    assert ability.can_activate(repeater, state, game)
    assert ability.repeatable_birds(repeater, state, game) == [stuck]


def test_repeat_never_repeats_another_repeater():
    game, [state] = scene()
    ability = ab.RepeatBrownPower(hunt_only=False)
    mine = host(state, ability)
    other = host(state, ab.RepeatBrownPower(hunt_only=False))
    assert not ability.can_activate(mine, state, game)
    assert not other.bird.ability.can_activate(other, state, game)


def test_repeat_ignores_powers_in_other_habitats():
    game, [state] = scene()
    ability = ab.RepeatBrownPower(hunt_only=False)
    repeater = host(state, ability, F)
    host(state, ab.GainFromSupply(S), G)
    assert not ability.can_activate(repeater, state, game)


def test_repeat_hunt_needs_a_predator_that_can_hunt():
    game, [state] = scene()
    ability = ab.RepeatBrownPower(hunt_only=True)
    repeater = host(state, ability)
    host(state, ab.GainFromSupply(S))  # not a predator
    assert not ability.can_activate(repeater, state, game)
    host(state, ab.HuntForFood(FI))
    game.birdfeeder.dice = [FoodDie.WORM] * 5
    assert not ability.can_activate(repeater, state, game)  # nothing to roll
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    assert ability.can_activate(repeater, state, game)


def test_repeat_never_offers_the_power_that_cannot_be_activated():
    game, [state] = scene()
    state.player.script = ["GAINER"]
    repeater = host(state, ab.RepeatBrownPower(hunt_only=False))
    place(state, F, make_bird("TUCKER", ability=ab.TuckAndDraw()))  # empty hand
    place(state, F, make_bird("GAINER", ability=ab.GainFromSupply(S)))
    place(state, F, make_bird("OTHER-GAINER", ability=ab.GainFromSupply(W)))
    ab.RepeatBrownPower(hunt_only=False).activate(repeater, state, game)
    assert state.player.log[0][1] == ["GAINER", "OTHER-GAINER"]


# ---------------------------------------------------------------------------
# The engine only offers powers that can be activated
# ---------------------------------------------------------------------------


def solo(*script):
    player = ScriptedPlayer(*script)
    game, [state] = make_game(player)
    return game, state, player


def test_brown_powers_that_cannot_be_activated_are_skipped_without_a_prompt():
    game, state, player = solo("YES")
    place(state, G, make_bird("TUCKER", habitats=[G], ability=ab.TuckAndDraw()))  # empty hand
    place(state, G, make_bird("GAINER", habitats=[G], ability=ab.GainFromSupply(S)))
    state.activate_brown_abilities(G, game)
    assert player.prompts == ["Activate GAINER ability?"]
    assert state.food == [S]


def test_brown_powers_are_checked_when_their_turn_comes_not_up_front():
    # Powers run right to left. The right-hand bird draws the card that the left-hand bird needs to tuck
    game, state, player = solo("YES", "YES")
    game.bird_tray = []
    tucker = place(state, G, make_bird("TUCKER", habitats=[G], ability=ab.TuckAndDraw()))
    place(state, G, make_bird("DRAWER", habitats=[G], ability=ab.DrawOne()))
    state.activate_brown_abilities(G, game)
    assert player.prompts == ["Activate DRAWER ability?", "Activate TUCKER ability?"]
    assert tucker.tucked_cards == 1


def test_a_brown_power_that_can_be_activated_is_still_offered():
    game, state, player = solo("NO")
    hand(state, "CARD")
    place(state, G, make_bird("TUCKER", habitats=[G], ability=ab.TuckAndDraw()))
    state.activate_brown_abilities(G, game)
    assert player.prompts == ["Activate TUCKER ability?"]
    assert names_in_hand(state) == ["CARD"]


def names_in_hand(state):
    return [bird.name for bird in state.birds_in_hand]


def test_playing_a_bird_with_no_power_does_not_ask_about_activating_it():
    game, state, player = solo()
    [bird] = hand(state, make_bird("PLAIN"))
    state.play_bird(bird, game)
    assert player.prompts == []


def test_a_white_power_that_cannot_be_activated_is_not_offered():
    game, state, player = solo()
    [bird] = hand(state, make_bird("DOUBLE", habitats=[G], ability=ab.PlayAdditionalBird()))
    state.play_bird(bird, game)  # nothing else in hand to play
    assert player.prompts == []


def test_a_white_power_that_can_be_activated_is_offered():
    game, state, player = solo("NO")
    [bird] = hand(state, make_bird("GIFT", ability=ab.GainThreeFromSupply(S)))
    state.play_bird(bird, game)
    assert player.prompts == ["Activate GIFT ability?"]
    assert state.food == []


def test_pink_powers_that_cannot_be_activated_are_not_offered_and_stay_available():
    mine_player = ScriptedPlayer("YES", name="mine")
    game, [mine, _theirs] = make_game(mine_player, ScriptedPlayer(name="theirs"))
    ability = ab.OtherPlaysBirdTuck(F)
    watcher = place(mine, F, make_bird("WATCHER", ability=ability), game=game)
    trigger = game.on_bird_played_in[F]
    assert isinstance(trigger, Trigger)

    trigger(game)  # empty hand: nothing to tuck
    assert mine_player.prompts == []
    assert watcher.pink_available

    hand(mine, "CARD")
    trigger(game)
    assert mine_player.prompts == ["Activate WATCHER ability?"]
    assert watcher.tucked_cards == 1
    assert not watcher.pink_available


# ---------------------------------------------------------------------------
# Every core bird
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bird", BIRDS, ids=lambda b: b.name)
def test_every_core_power_answers_can_activate_on_an_empty_board(bird):
    game, [state] = scene()
    bird_state = place(state, bird.habitats[0], bird)
    assert isinstance(bird.ability.can_activate(bird_state, state, game), bool)


def random_scene(seed: int, bird):
    """A messy mid-game: a random board, hands, food, feeder and decks, with `bird` somewhere on the board."""
    rng = random.Random(seed)
    players: list[Player] = [RandomBot(), RandomBot()]
    game, states = make_game(*players, deck_size=rng.randint(6, 12))
    game.bird_tray = game.bird_tray[: rng.randint(0, 3)]
    game.birdfeeder.dice = [rng.choice(list(FoodDie)) for _ in range(rng.randint(1, 5))]
    game.bonus_deck = rng.sample(BONUS_CARDS, rng.randint(0, 3))

    for state in states:
        state.food = [rng.choice(list(Food)) for _ in range(rng.randint(0, 4))]
        state.birds_in_hand = [rng.choice(BIRDS) for _ in range(rng.randint(0, 3))]
        for _ in range(rng.randint(0, 6)):
            other = rng.choice(BIRDS)
            habitat = rng.choice(other.habitats)
            if len(state.board.rows[habitat]) < 5:
                state.board.rows[habitat].append(BirdState(other, eggs=rng.randint(0, other.nest_size)))

    me = states[0]
    habitat = rng.choice(bird.habitats)
    if len(me.board.rows[habitat]) == 5:
        me.board.rows[habitat].pop()
    bird_state = BirdState(bird, eggs=rng.randint(0, bird.nest_size), cached_food=rng.randint(0, 2))
    me.board.rows[habitat].append(bird_state)
    return game, me, bird_state


def snapshot(game, me, bird_state):
    def board(state):
        return [
            (habitat.name, bs.name, bs.eggs, bs.cached_food, bs.tucked_cards)
            for habitat, row in state.board.rows.items()
            for bs in row
        ]

    return (
        [
            (
                sorted(f.name for f in ps.food),
                [b.name for b in ps.birds_in_hand],
                [c.name for c in ps.bonus_cards],
                board(ps),
                ps.end_of_turn_discards,
            )
            for ps in game.player_states
        ],
        [b.name for b in game.bird_deck],
        [b.name for b in game.discarded_birds],
        [b.name for b in game.bird_tray],
        [d.name for d in game.birdfeeder.dice],
        [c.name for c in game.bonus_deck],
        [c.name for c in game.discarded_bonus_cards],
    )


def test_the_brown_noop_helper_is_still_activatable():
    game, [state] = scene()
    assert can(BrownNoop(), game, state)
