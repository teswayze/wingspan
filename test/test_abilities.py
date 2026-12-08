"""Bird powers, one at a time. Each test activates a power directly on a hand-built board and checks the result."""

import pytest
from support import (
    BrownNoop,
    ScriptedPlayer,
    egg_sink,
    force_rolls,
    hand,
    make_bird,
    make_game,
    names,
    place,
)

from wingspan.ability import Trigger
from wingspan.bird import Habitat, NestType
from wingspan.bonus import BonusCard
from wingspan.expansions.core import abilities as ab
from wingspan.food import Food, FoodDie, SumFoodCost

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS
W, S, FR, FI, M = Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE
BOWL, CAVITY, STAR = NestType.BOWL, NestType.CAVITY, NestType.STAR


def scene(*scripts, deck_size=40, journal=None):
    """A game with one player per script (named P0, P1, ...). Returns (game, player states, scripted players).

    Pass a shared `journal` list to record the order in which players are asked to decide.
    """
    scripts = scripts or ((),)  # no arguments means one player with no scripted decisions
    players = [ScriptedPlayer(*script, name=f"P{i}", journal=journal) for i, script in enumerate(scripts)]
    game, states = make_game(*players, deck_size=deck_size)
    return game, states, players


def run(ability, state, game, habitat=F, bird=None, **state_kwargs):
    """Put a bird with this power on the board (no nest by default, so it never soaks up eggs) and activate it."""
    bird = bird if bird is not None else make_bird(habitats=[habitat], nest=None, nest_size=0)
    bird.ability = ability
    bird_state = place(state, habitat, bird, **state_kwargs)
    ability.activate(bird_state, state, game)
    return bird_state


class Bonus(BonusCard):
    def __init__(self, label):
        self.label = label

    @property
    def name(self):
        return self.label

    def description(self):
        return self.label

    def score(self, player_state):
        return 0


def count_calls():
    calls = []
    return calls, lambda _game_state: calls.append(1)


# ---------------------------------------------------------------------------
# Eggs
# ---------------------------------------------------------------------------


def test_lay_egg_on_any_bird_goes_where_the_player_chooses():
    game, [state], [_player] = scene(("B",))
    a = place(state, F, make_bird("A"))
    b = place(state, F, make_bird("B"))
    run(ab.LayEggOnAnyBird(), state, game)
    assert (a.eggs, b.eggs) == (0, 1)


def test_lay_egg_on_any_bird_with_no_room_does_nothing():
    game, [state], _ = scene()
    full = place(state, F, make_bird(nest_size=1), eggs=1)
    run(ab.LayEggOnAnyBird(), state, game)
    assert full.eggs == 1


def test_lay_egg_on_this_bird():
    game, [state], _ = scene()
    other = place(state, F, make_bird("OTHER"))
    bird_state = run(ab.LayEggOnThisBird(), state, game, bird=make_bird(nest_size=2))
    assert (bird_state.eggs, other.eggs) == (1, 0)


def test_lay_egg_on_this_bird_respects_the_nest_size():
    game, [state], _ = scene()
    bird_state = place(state, F, make_bird(nest_size=2), eggs=2)
    ab.LayEggOnThisBird().activate(bird_state, state, game)
    assert bird_state.eggs == 2


def test_all_players_lay_on_nest_gives_the_active_player_a_second_egg_on_a_different_bird():
    game, [p0, p1, p2], [pl0, pl1, pl2] = scene(("A1", "A3"), (), ("C2",))
    a1, a2, a3 = (place(p0, F, make_bird(f"A{i}", nest=BOWL)) for i in (1, 2, 3))
    place(p0, F, make_bird("NOT-A-BOWL", nest=CAVITY))
    place(p1, F, make_bird("B1", nest=CAVITY))
    c1 = place(p2, F, make_bird("C1", nest=BOWL))
    c2 = place(p2, F, make_bird("C2", nest=STAR))
    run(ab.AllPlayersLayOnNest(BOWL), p0, game, habitat=G)
    assert (a1.eggs, a2.eggs, a3.eggs) == (1, 0, 1)
    assert (c1.eggs, c2.eggs) == (0, 1)
    assert p1.board.num_eggs() == 0
    assert pl0.log[0][1] == ["A1", "A2", "A3"] and pl0.log[1][1] == ["A2", "A3"]
    assert pl2.log[0][1] == ["C1", "C2"]
    for player in (pl0, pl1, pl2):
        player.assert_script_used()


def test_all_players_lay_on_nest_with_a_single_qualifying_bird_lays_only_one_egg():
    game, [p0, p1], _ = scene((), ())
    only = place(p0, F, make_bird("ONLY", nest=BOWL, nest_size=5))
    theirs = place(p1, F, make_bird("THEIRS", nest=BOWL))
    run(ab.AllPlayersLayOnNest(BOWL), p0, game, habitat=G)
    assert (only.eggs, theirs.eggs) == (1, 1)


def test_all_players_lay_on_nest_skips_players_with_no_room():
    game, [p0, p1], _ = scene((), ())
    place(p0, F, make_bird("MINE", nest=BOWL))
    place(p1, F, make_bird("FULL", nest=BOWL, nest_size=1), eggs=1)
    run(ab.AllPlayersLayOnNest(BOWL), p0, game, habitat=G)
    assert p1.board.num_eggs() == 1


# ---------------------------------------------------------------------------
# Tucking
# ---------------------------------------------------------------------------


def test_tuck_and_draw_tucks_the_chosen_card_then_draws_one():
    game, [state], _ = scene(("H2", "DRAW_FROM_DECK"))
    hand(state, "H1", "H2")
    bird_state = run(ab.TuckAndDraw(), state, game)
    assert bird_state.tucked_cards == 1
    assert names(state.birds_in_hand) == ["H1", "DECK-0"]


def test_tuck_and_draw_does_nothing_without_a_card_to_tuck():
    game, [state], _ = scene()
    bird_state = run(ab.TuckAndDraw(), state, game)
    assert bird_state.tucked_cards == 0 and state.birds_in_hand == []


def test_discard_food_tuck_two_pays_food_and_tucks_from_the_deck():
    game, [state], _ = scene()
    state.food = [S, W]
    bird_state = run(ab.DiscardFoodTuckTwo(S), state, game)
    assert state.food == [W]
    assert bird_state.tucked_cards == 2
    assert len(game.bird_deck) == 38
    assert state.birds_in_hand == []


def test_discard_food_tuck_two_needs_the_right_food():
    game, [state], _ = scene()
    state.food = [W]
    bird_state = run(ab.DiscardFoodTuckTwo(S), state, game)
    assert state.food == [W] and bird_state.tucked_cards == 0 and len(game.bird_deck) == 40


def test_tuck_and_lay_egg_on_this_bird():
    game, [state], _ = scene()
    hand(state, "H")
    bird_state = run(ab.TuckAndLayEggOnThis(), state, game, bird=make_bird(nest_size=2))
    assert (bird_state.tucked_cards, bird_state.eggs) == (1, 1)
    assert state.birds_in_hand == []


def test_tuck_and_lay_egg_on_this_bird_without_a_card_lays_nothing():
    game, [state], _ = scene()
    bird_state = run(ab.TuckAndLayEggOnThis(), state, game, bird=make_bird(nest_size=2))
    assert (bird_state.tucked_cards, bird_state.eggs) == (0, 0)


def test_tuck_and_lay_egg_on_this_bird_with_a_full_nest_still_tucks():
    game, [state], _ = scene()
    hand(state, "H")
    bird_state = place(state, F, make_bird(nest_size=1), eggs=1)
    ab.TuckAndLayEggOnThis().activate(bird_state, state, game)
    assert (bird_state.tucked_cards, bird_state.eggs) == (1, 1)


def test_tuck_and_lay_egg_on_any_bird():
    game, [state], _ = scene()
    hand(state, "H")
    other = place(state, F, make_bird("OTHER"))
    bird_state = run(ab.TuckAndLayEggOnAnyBird(), state, game)
    assert bird_state.tucked_cards == 1 and other.eggs == 1


def test_tuck_and_lay_egg_on_any_bird_without_a_card_lays_nothing():
    game, [state], _ = scene()
    other = place(state, F, make_bird("OTHER"))
    run(ab.TuckAndLayEggOnAnyBird(), state, game)
    assert other.eggs == 0


def test_tuck_then_gain_a_fixed_food():
    game, [state], _ = scene()
    hand(state, "H")
    run(ab.TuckThenGain([S]), state, game)
    assert state.food == [S]


def test_tuck_then_gain_a_choice_of_food():
    game, [state], [player] = scene(("FISH",))
    hand(state, "H")
    run(ab.TuckThenGain([S, FI]), state, game)
    assert state.food == [FI]
    assert player.log[0][1] == ["SEED", "FISH"]


def test_tuck_then_gain_needs_a_card_to_tuck():
    game, [state], _ = scene()
    run(ab.TuckThenGain([S]), state, game)
    assert state.food == []


# ---------------------------------------------------------------------------
# Predators
# ---------------------------------------------------------------------------


def test_hunt_for_food_rolls_the_dice_outside_the_feeder(monkeypatch):
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT]  # two dice are in the "hand"
    unused = force_rolls(monkeypatch, FoodDie.FISH, FoodDie.WORM)
    calls, spy = count_calls()
    game.on_successful_hunt = spy
    bird_state = run(ab.HuntForFood(FI), state, game)
    assert bird_state.cached_food == 1
    assert calls == [1]
    assert list(unused) == []
    assert state.food == []


def test_hunt_for_food_fails_without_a_matching_die(monkeypatch):
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT]
    force_rolls(monkeypatch, FoodDie.MOUSE, FoodDie.WORM)
    calls, spy = count_calls()
    game.on_successful_hunt = spy
    bird_state = run(ab.HuntForFood(FI), state, game)
    assert bird_state.cached_food == 0 and calls == []


def test_hunt_for_food_with_a_full_feeder_has_nothing_to_roll(monkeypatch):
    game, [state], _ = scene()
    force_rolls(monkeypatch)  # any roll would raise
    bird_state = run(ab.HuntForFood(FI), state, game)
    assert bird_state.cached_food == 0


@pytest.mark.parametrize(
    "hunted, face, success",
    [
        (S, FoodDie.WORM_OR_SEED, True),
        (W, FoodDie.WORM_OR_SEED, True),
        (FI, FoodDie.WORM_OR_SEED, False),
    ],
)
def test_hunt_for_food_counts_the_worm_or_seed_face(monkeypatch, hunted, face, success):
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    force_rolls(monkeypatch, face)
    bird_state = run(ab.HuntForFood(hunted), state, game)
    assert (bird_state.cached_food == 1) is success


def test_hunt_for_bird_tucks_a_small_card():
    game, [state], _ = scene()
    game.bird_deck.append(make_bird("TOP", wingspan=49))
    calls, spy = count_calls()
    game.on_successful_hunt = spy
    bird_state = run(ab.HuntForBird(50), state, game)
    assert bird_state.tucked_cards == 1 and calls == [1]
    assert game.discarded_birds == [] and "TOP" not in names(game.bird_deck)


def test_hunt_for_bird_needs_a_wingspan_strictly_below_the_limit():
    game, [state], _ = scene()
    game.bird_deck.append(make_bird("TOP", wingspan=50))
    calls, spy = count_calls()
    game.on_successful_hunt = spy
    bird_state = run(ab.HuntForBird(50), state, game)
    assert bird_state.tucked_cards == 0 and calls == []
    assert names(game.discarded_birds) == ["TOP"]


# ---------------------------------------------------------------------------
# Food
# ---------------------------------------------------------------------------


def test_gain_food_if_available_takes_a_die_of_the_right_food():
    game, [state], _ = scene()
    run(ab.GainFoodIfAvailable([S], option_to_cache=False), state, game)
    assert state.food == [S]
    assert FoodDie.SEED not in game.birdfeeder.dice and len(game.birdfeeder.dice) == 4


def test_gain_food_if_available_does_nothing_when_the_feeder_has_none():
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.FISH, FoodDie.FRUIT]
    run(ab.GainFoodIfAvailable([S], option_to_cache=False), state, game)
    assert state.food == [] and len(game.birdfeeder.dice) == 3


def test_gain_food_if_available_with_a_choice_of_foods():
    game, [state], [player] = scene(("FISH",))
    run(ab.GainFoodIfAvailable([FI, M], option_to_cache=False), state, game)
    assert state.food == [FI]
    assert sorted(player.log[0][1]) == ["FISH", "MOUSE"]


def test_gain_any_die_from_the_feeder():
    game, [state], _ = scene(("MOUSE",))
    run(ab.GainFoodIfAvailable(None, option_to_cache=False), state, game)
    assert state.food == [M]


def test_gain_food_if_available_can_cache_it_instead():
    game, [state], [player] = scene(("YES",))
    bird_state = run(ab.GainFoodIfAvailable([S], option_to_cache=True), state, game)
    assert bird_state.cached_food == 1 and state.food == []
    assert player.prompts == ["Cache the gained SEED?"]


def test_gain_food_if_available_can_decline_to_cache():
    game, [state], _ = scene(("NO",))
    bird_state = run(ab.GainFoodIfAvailable([S], option_to_cache=True), state, game)
    assert bird_state.cached_food == 0 and state.food == [S]


def test_gain_food_if_available_does_not_offer_to_cache_nothing():
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM] * 2 + [FoodDie.FISH] * 3
    run(ab.GainFoodIfAvailable([S], option_to_cache=True), state, game)  # no prompt expected


def test_eat_eggs_trades_an_egg_from_another_bird_for_food():
    game, [state], [player] = scene(("FISH", "SEED"))
    other = place(state, F, make_bird("OTHER"), eggs=1)
    bird_state = run(ab.EatEggs(2), state, game, bird=make_bird(nest_size=3), eggs=2)
    assert other.eggs == 0 and bird_state.eggs == 2
    assert state.food == [FI, S]
    assert player.log[0][1] == ["WORM", "SEED", "FRUIT", "FISH", "MOUSE"]


def test_eat_eggs_cannot_use_its_own_eggs():
    game, [state], _ = scene()
    bird_state = run(ab.EatEggs(2), state, game, bird=make_bird(nest_size=3), eggs=2)
    assert bird_state.eggs == 2 and state.food == []


def test_eat_eggs_does_nothing_without_eggs():
    game, [state], _ = scene()
    place(state, F, make_bird("OTHER"))
    run(ab.EatEggs(1), state, game)
    assert state.food == []


def test_birdfeeder_draft_lets_everyone_take_a_die_starting_with_the_chosen_player():
    journal = []
    game, [p0, p1, p2], _ = scene(("P1", "WORM"), ("FISH",), ("SEED",), journal=journal)
    run(ab.BirdfeederDraft(), p0, game)
    assert (p0.food, p1.food, p2.food) == ([W], [FI], [S])
    assert len(game.birdfeeder.dice) == 2
    assert [name for name, _ in journal] == ["P0", "P1", "P2", "P0"]  # P0 chooses, then P1, P2, P0 take dice


def test_cache_from_supply():
    game, [state], _ = scene()
    bird_state = run(ab.CacheFromSupply(FI), state, game)
    assert bird_state.cached_food == 1 and state.food == []


def test_gain_from_supply():
    game, [state], _ = scene()
    run(ab.GainFromSupply(M), state, game)
    assert state.food == [M]
    assert len(game.birdfeeder.dice) == 5


def test_all_players_gain_from_supply():
    game, [a, b, c], _ = scene((), (), ())
    run(ab.AllPlayersGainFromSupply(FR), a, game)
    assert (a.food, b.food, c.food) == ([FR], [FR], [FR])


def test_trade_food_swaps_for_a_different_type():
    game, [state], [player] = scene(("FISH",))
    state.food = [W]
    run(ab.TradeFood(), state, game)
    assert state.food == [FI]
    assert "WORM" not in player.log[0][1]


def test_trade_food_chooses_which_food_to_give():
    game, [state], _ = scene(("SEED", "MOUSE"))
    state.food = [W, S, S]
    run(ab.TradeFood(), state, game)
    assert sorted(f.name for f in state.food) == ["MOUSE", "SEED", "WORM"]


def test_trade_food_without_food_does_nothing():
    game, [state], _ = scene()
    run(ab.TradeFood(), state, game)
    assert state.food == []


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------


def test_all_players_draw_one_from_the_deck():
    game, [a, b, c], _ = scene((), (), ())
    run(ab.AllPlayersDraw(), a, game)
    assert sorted(names(a.birds_in_hand + b.birds_in_hand + c.birds_in_hand)) == ["DECK-0", "DECK-1", "DECK-2"]
    assert all(len(s.birds_in_hand) == 1 for s in (a, b, c))
    assert len(game.bird_tray) == 3


def test_draw_one_may_take_from_the_tray():
    game, [state], _ = scene(("TRAY-0",))
    run(ab.DrawOne(), state, game)
    assert names(state.birds_in_hand) == ["TRAY-0"]


def test_discard_egg_to_draw_two():
    game, [state], _ = scene(("DRAW_FROM_DECK", "DRAW_FROM_DECK"))
    egg_bird = place(state, F, make_bird(), eggs=1)
    run(ab.DiscardEggDrawTwo(), state, game)
    assert egg_bird.eggs == 0
    assert names(state.birds_in_hand) == ["DECK-0", "DECK-1"]


def test_discard_egg_to_draw_two_needs_an_egg():
    game, [state], _ = scene()
    run(ab.DiscardEggDrawTwo(), state, game)
    assert state.birds_in_hand == []


@pytest.mark.parametrize("num_drawn", [1, 2])
def test_draw_then_discard_at_end_of_turn(num_drawn):
    game, [state], _ = scene(*[("DRAW_FROM_DECK",) * num_drawn])
    run(ab.DrawThenDiscardAtEnd(num_drawn), state, game)
    assert len(state.birds_in_hand) == num_drawn
    assert state.end_of_turn_discards == 1


def test_benefit_for_smallest_forest_feeds_everyone_tied_for_fewest_in_turn_order():
    game, [p0, p1, p2], _ = scene((), ("FISH",), ("SEED",))
    for _ in range(2):
        place(p0, F)
    place(p1, F)
    place(p2, F)
    run(ab.BenefitForSmallest(F), p0, game, habitat=G)
    assert (p0.food, p1.food, p2.food) == ([], [FI], [S])


def test_benefit_for_smallest_includes_the_active_player_when_tied():
    game, [p0, p1], _ = scene(("WORM",), ())
    place(p1, F)
    place(p1, F)
    run(ab.BenefitForSmallest(F), p0, game, habitat=G)
    assert (p0.food, p1.food) == ([W], [])


def test_benefit_for_smallest_wetlands_draws_a_card():
    game, [p0, p1, p2], _ = scene(("DRAW_FROM_DECK",), (), ("DRAW_FROM_DECK",))
    place(p1, WET)
    run(ab.BenefitForSmallest(WET), p0, game, habitat=G)
    assert names(p0.birds_in_hand) == ["DECK-0"]
    assert p1.birds_in_hand == []
    assert names(p2.birds_in_hand) == ["DECK-1"]


def test_move_if_rightmost_moves_the_bird_to_the_chosen_habitat():
    game, [state], [player] = scene(("GRASSLAND",))
    left = place(state, F, make_bird("LEFT", habitats=[F, G, WET]))
    mover = run(
        ab.MoveIfRightmost(), state, game, bird=make_bird("MOVER", habitats=[F, G, WET], nest=None, nest_size=0)
    )
    assert state.board.rows[F] == [left]
    assert state.board.rows[G] == [mover]
    assert player.log[0][1] == ["GRASSLAND", "WETLANDS"]


def test_move_if_rightmost_goes_to_the_far_end_of_the_new_row():
    game, [state], _ = scene(("WETLANDS",))
    first = place(state, WET, make_bird("FIRST", habitats=[F, G, WET]))
    mover = run(
        ab.MoveIfRightmost(), state, game, bird=make_bird("MOVER", habitats=[F, G, WET], nest=None, nest_size=0)
    )
    assert state.board.rows[WET] == [first, mover]


def test_move_if_rightmost_does_nothing_if_another_bird_is_to_the_right():
    game, [state], _ = scene()
    mover = place(state, F, make_bird("MOVER", habitats=[F, G, WET]))
    right = place(state, F, make_bird("RIGHT"))
    ab.MoveIfRightmost().activate(mover, state, game)
    assert state.board.rows[F] == [mover, right]
    assert state.board.rows[G] == []


def test_move_if_rightmost_cannot_move_into_a_full_habitat():
    game, [state], _ = scene()
    for _ in range(5):
        place(state, G)
    mover = place(state, F, make_bird("MOVER", habitats=[F, G, WET]))
    ab.MoveIfRightmost().activate(mover, state, game)  # only wetlands is open, so no decision
    assert state.board.rows[WET] == [mover]


def test_move_if_rightmost_stays_put_when_every_other_habitat_is_full():
    game, [state], _ = scene()
    for habitat in (G, WET):
        for _ in range(5):
            place(state, habitat)
    mover = place(state, F, make_bird("MOVER", habitats=[F, G, WET]))
    ab.MoveIfRightmost().activate(mover, state, game)
    assert state.board.rows[F] == [mover]


# ---------------------------------------------------------------------------
# Repeating powers
# ---------------------------------------------------------------------------


def test_repeat_brown_power_applies_the_effect_to_the_copied_bird():
    game, [state], _ = scene()
    target = place(state, F, make_bird("TARGET", ability=ab.CacheFromSupply(FI)))
    repeater = run(ab.RepeatBrownPower(hunt_only=False), state, game)
    assert target.cached_food == 1
    assert repeater.cached_food == 0


def test_repeat_brown_power_tucks_behind_the_copied_bird_not_the_repeater():
    game, [state], _ = scene(("DRAW_FROM_DECK",))
    hand(state, "H")
    target = place(state, F, make_bird("TARGET", ability=ab.TuckAndDraw()))
    repeater = run(ab.RepeatBrownPower(hunt_only=False), state, game)
    assert (target.tucked_cards, repeater.tucked_cards) == (1, 0)


def test_repeat_brown_power_lets_the_player_choose_among_brown_powers_only():
    game, [state], [player] = scene(("Y",))
    x = place(state, F, make_bird("X", ability=ab.CacheFromSupply(FI)))
    place(state, F, make_bird("Y", ability=ab.GainFromSupply(S)))
    place(state, F, make_bird("WHITE", ability=ab.NoAbility()))
    place(state, F, make_bird("PINK", ability=ab.Scavenge()))
    place(state, G, make_bird("OTHER-HABITAT", ability=ab.GainFromSupply(M)))
    run(ab.RepeatBrownPower(hunt_only=False), state, game)
    assert player.log[0][1] == ["X", "Y"]
    assert state.food == [S] and x.cached_food == 0


def test_repeat_brown_power_with_nothing_to_repeat_does_nothing():
    game, [state], _ = scene()
    place(state, F, make_bird("WHITE", ability=ab.NoAbility()))
    run(ab.RepeatBrownPower(hunt_only=False), state, game)


def test_repeat_brown_power_never_repeats_another_repeater():
    game, [state], _ = scene()
    other_repeater = place(state, F, make_bird("R2", ability=ab.RepeatBrownPower(hunt_only=False)))
    ab.RepeatBrownPower(hunt_only=False).activate(other_repeater, state, game)  # would recurse forever if it could


def test_two_repeaters_in_one_habitat_do_not_recurse(monkeypatch):
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    force_rolls(monkeypatch, FoodDie.FISH)
    hunter = place(state, F, make_bird("HUNTER", ability=ab.HuntForFood(FI)))
    place(state, F, make_bird("HUNT-REPEATER", ability=ab.RepeatBrownPower(hunt_only=True)))
    run(ab.RepeatBrownPower(hunt_only=False), state, game)
    assert hunter.cached_food == 1


def test_repeat_hunt_power_only_repeats_predators(monkeypatch):
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    force_rolls(monkeypatch, FoodDie.FISH)
    place(state, F, make_bird("NOT-A-HUNTER", ability=ab.CacheFromSupply(FI)))
    hunter = place(state, F, make_bird("HUNTER", ability=ab.HuntForFood(FI)))
    run(ab.RepeatBrownPower(hunt_only=True), state, game)
    assert hunter.cached_food == 1


def test_repeat_hunt_power_offers_every_predator_in_the_habitat():
    game, [state], [player] = scene(("BIRD-HUNTER",))
    game.bird_deck.append(make_bird("TOP", wingspan=10))
    place(state, F, make_bird("FOOD-HUNTER", ability=ab.HuntForFood(FI)))
    bird_hunter = place(state, F, make_bird("BIRD-HUNTER", ability=ab.HuntForBird(50)))
    run(ab.RepeatBrownPower(hunt_only=True), state, game)
    assert player.log[0][1] == ["FOOD-HUNTER", "BIRD-HUNTER"]
    assert bird_hunter.tucked_cards == 1


def test_repeat_hunt_power_with_no_predator_does_nothing():
    game, [state], _ = scene()
    place(state, F, make_bird("X", ability=ab.CacheFromSupply(FI)))
    run(ab.RepeatBrownPower(hunt_only=True), state, game)


# ---------------------------------------------------------------------------
# White powers (when played)
# ---------------------------------------------------------------------------


def test_gain_three_from_supply():
    game, [state], _ = scene()
    run(ab.GainThreeFromSupply(FR), state, game)
    assert state.food == [FR, FR, FR]


def test_bird_card_draft_deals_players_plus_one_and_the_player_keeps_the_last_card():
    game, [p0, p1, p2], [pl0, pl1, pl2] = scene(("DECK-2",), ("DECK-0",), ("DECK-3",))
    run(ab.BirdCardDraft(), p0, game)
    assert names(p0.birds_in_hand) == ["DECK-2", "DECK-1"]
    assert names(p1.birds_in_hand) == ["DECK-0"]
    assert names(p2.birds_in_hand) == ["DECK-3"]
    assert [len(options) for _, options in pl0.log + pl1.log + pl2.log] == [4, 3, 2]
    assert len(game.bird_deck) == 36


def test_bird_card_draft_proceeds_clockwise_from_the_active_player():
    journal = []
    game, [_p0, p1, _p2], _ = scene(("DECK-0",), ("DECK-1",), ("DECK-2",), journal=journal)
    run(ab.BirdCardDraft(), p1, game)  # p1 is active: order is p1, p2, p0, then p1 keeps the last card
    assert [name for name, _ in journal] == ["P1", "P2", "P0"]
    assert names(p1.birds_in_hand) == ["DECK-1", "DECK-3"]


def test_no_ability_does_nothing():
    game, [state], _ = scene()
    bird_state = run(ab.NoAbility(), state, game)
    assert (state.food, state.birds_in_hand, bird_state.eggs, bird_state.cached_food) == ([], [], 0, 0)


def test_lay_on_typed_nests_lays_an_egg_on_each_matching_bird_with_room():
    game, [state], _ = scene()
    bowl = place(state, F, make_bird(nest=BOWL, nest_size=3))
    full_bowl = place(state, F, make_bird(nest=BOWL, nest_size=2), eggs=2)
    star = place(state, G, make_bird(nest=STAR, nest_size=2))
    cavity = place(state, G, make_bird(nest=CAVITY))
    none = place(state, G, make_bird(nest=None, nest_size=0))
    run(ab.LayOnTypedNests(BOWL), state, game)
    assert [b.eggs for b in (bowl, full_bowl, star, cavity, none)] == [1, 2, 1, 0, 0]


def test_draw_two_bonus_cards_keep_one():
    game, [state], [player] = scene(("B1",))
    game.bonus_deck = [Bonus("B0"), Bonus("B1"), Bonus("B2")]
    run(ab.DrawTwoBonusKeepOne(), state, game)
    assert [card.name for card in state.bonus_cards] == ["B1"]
    assert [card.name for card in game.bonus_deck] == ["B0"]
    assert player.log[0][1] == ["B2", "B1"]


def test_draw_two_bonus_cards_keeps_existing_bonus_cards():
    game, [state], _ = scene(("B2",))
    game.bonus_deck = [Bonus("B0"), Bonus("B1"), Bonus("B2")]
    state.bonus_cards = [Bonus("MINE")]
    run(ab.DrawTwoBonusKeepOne(), state, game)
    assert [card.name for card in state.bonus_cards] == ["MINE", "B2"]


def test_draw_two_cards():
    game, [state], _ = scene(("TRAY-0", "DRAW_FROM_DECK"))
    run(ab.DrawTwo(), state, game)
    assert names(state.birds_in_hand) == ["TRAY-0", "DECK-0"]


def test_play_additional_bird_plays_the_chosen_bird_in_this_habitat():
    game, [state], [player] = scene(("A2",))
    sink = egg_sink(state, WET, eggs=1)
    _a1, a2, _grassland_only, _too_pricey = hand(
        state,
        make_bird("A1", ability=BrownNoop()),
        make_bird("A2", ability=BrownNoop()),
        make_bird("GRASSLAND-ONLY", habitats=[G]),
        make_bird("PRICEY", cost=SumFoodCost(FI, FI, FI)),
    )
    acting = run(ab.PlayAdditionalBird(), state, game)
    assert player.log[0][1] == ["A1", "A2"]
    assert [bs.bird for bs in state.board.rows[F]] == [acting.bird, a2]
    assert names(state.birds_in_hand) == ["A1", "GRASSLAND-ONLY", "PRICEY"]
    assert sink.eggs == 0  # the second bird in the forest costs an egg


def test_play_additional_bird_pays_the_birds_food_cost():
    game, [state], _ = scene()
    state.food = [S, S, W]
    egg_sink(state, WET, eggs=1)
    hand(state, make_bird("COSTLY", cost=SumFoodCost(S, S), ability=BrownNoop()))
    run(ab.PlayAdditionalBird(), state, game)
    assert state.food == [W]
    assert len(state.board.rows[F]) == 2


def test_play_additional_bird_needs_a_legal_play():
    game, [state], _ = scene()
    hand(state, make_bird("NO-EGGS", ability=BrownNoop()))  # second forest bird needs an egg
    run(ab.PlayAdditionalBird(), state, game)
    assert names(state.birds_in_hand) == ["NO-EGGS"]
    assert len(state.board.rows[F]) == 1


def test_gain_all_matching_food_from_the_feeder():
    game, [state], _ = scene()
    game.birdfeeder.dice = [FoodDie.SEED, FoodDie.SEED, FoodDie.WORM, FoodDie.FISH, FoodDie.WORM_OR_SEED]
    run(ab.GainAllFromFeeder(S), state, game)
    assert state.food == [S, S, S]
    assert sorted(d.name for d in game.birdfeeder.dice) == ["FISH", "WORM"]


def test_draw_all_face_up_cards():
    game, [state], _ = scene()
    run(ab.DrawAllFromTray(), state, game)
    assert names(state.birds_in_hand) == ["TRAY-0", "TRAY-1", "TRAY-2"]
    assert game.bird_tray == []


# ---------------------------------------------------------------------------
# Pink powers and triggers
# ---------------------------------------------------------------------------


def test_only_pink_powers_can_register_for_a_trigger():
    _game, [state], _ = scene()
    brown = place(state, F, make_bird(ability=ab.GainFromSupply(S)))
    with pytest.raises(AssertionError):
        Trigger().register(brown, state)


def test_a_trigger_asks_each_available_owner_and_only_once_between_turns():
    game, [_actor, owner_a, owner_b], [_, pl_a, pl_b] = scene((), ("YES",), ("NO", "NO"))
    power = ab.OtherPlaysBirdGainFood(F, S)
    bird_a = place(owner_a, F, make_bird(ability=power), game=game)
    bird_b = place(owner_b, F, make_bird(ability=power), game=game)
    trigger = game.on_bird_played_in[F]

    trigger(game)
    assert owner_a.food == [S] and owner_b.food == []
    assert not bird_a.pink_available and bird_b.pink_available  # declining does not use it up

    trigger(game)  # owner_a is spent: only owner_b is asked again
    assert owner_a.food == [S]
    assert len(pl_a.log) == 1 and len(pl_b.log) == 2


def test_a_trigger_skips_birds_that_are_not_available():
    game, [_actor, owner], [_, owner_player] = scene((), ())
    bird = place(owner, F, make_bird(ability=ab.OtherPlaysBirdGainFood(F, S)), game=game)
    bird.pink_available = False
    game.on_bird_played_in[F](game)
    assert owner_player.log == [] and owner.food == []


def test_brood_parasite_lays_on_another_matching_nest_when_someone_lays_eggs():
    game, [actor, owner], _ = scene((), ("YES", "YES"))
    parasite = place(owner, F, make_bird("PARASITE", nest=BOWL, nest_size=6, ability=ab.BroodParasite(BOWL)), game=game)
    nest = place(owner, F, make_bird("NEST", nest=BOWL))
    place(owner, F, make_bird("CAVITY", nest=CAVITY))
    egg_sink(actor)

    actor.lay_eggs_action(game)
    assert (parasite.eggs, nest.eggs) == (0, 1)

    actor.lay_eggs_action(game)  # once between turns
    assert nest.eggs == 1

    owner.board.enable_pink_abilities()  # the owner has taken a turn
    actor.lay_eggs_action(game)
    assert nest.eggs == 2


def test_brood_parasite_can_use_star_nests():
    game, [actor, owner], _ = scene((), ("YES", "STAR-BIRD"))
    place(owner, F, make_bird("PARASITE", ability=ab.BroodParasite(NestType.GROUND)), game=game)
    place(owner, F, make_bird("GROUND-BIRD", nest=NestType.GROUND))
    star = place(owner, F, make_bird("STAR-BIRD", nest=STAR))
    egg_sink(actor)
    actor.lay_eggs_action(game)
    assert star.eggs == 1


def test_scavenge_gains_a_die_when_another_players_hunt_succeeds(monkeypatch):
    game, [hunter, owner], [_, _owner_player] = scene((), ("YES", "SEED"))
    scavenger = place(owner, F, make_bird(ability=ab.Scavenge()), game=game)
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT, FoodDie.FISH]
    force_rolls(monkeypatch, FoodDie.MOUSE)
    run(ab.HuntForFood(M), hunter, game)
    assert owner.food == [S]
    assert len(game.birdfeeder.dice) == 3
    assert not scavenger.pink_available


def test_scavenge_does_not_trigger_when_the_hunt_fails(monkeypatch):
    game, [hunter, owner], [_, owner_player] = scene((), ())
    place(owner, F, make_bird(ability=ab.Scavenge()), game=game)
    game.birdfeeder.dice = [FoodDie.WORM] * 4
    force_rolls(monkeypatch, FoodDie.FISH)
    run(ab.HuntForFood(M), hunter, game)
    assert owner_player.log == [] and owner.food == []


def test_scavenge_also_triggers_on_bird_hunts():
    game, [hunter, owner], _ = scene((), ("YES", "WORM"))
    place(owner, F, make_bird(ability=ab.Scavenge()), game=game)
    game.bird_deck.append(make_bird("TOP", wingspan=1))
    run(ab.HuntForBird(10), hunter, game)
    assert owner.food == [W]


def test_other_plays_bird_tuck_tucks_from_the_owners_hand():
    game, [actor, owner], _ = scene((), ("YES",))
    hand(owner, "SPARE")
    watcher = place(owner, WET, make_bird(habitats=[WET], ability=ab.OtherPlaysBirdTuck(WET)), game=game)
    [new_bird] = hand(actor, make_bird(habitats=[WET], ability=BrownNoop()))
    actor.play_bird(new_bird, game)
    assert watcher.tucked_cards == 1
    assert owner.birds_in_hand == []


def test_other_gains_food_cache_caches_when_the_right_food_is_taken():
    game, [actor, owner], [_actor_player, _owner_player] = scene(("FISH",), ("YES",))
    watcher = place(owner, F, make_bird(ability=ab.OtherGainsFoodCache(FI)), game=game)
    actor.gain_food_action(game)
    assert watcher.cached_food == 1 and owner.food == []
    assert not watcher.pink_available


def test_other_gains_food_cache_ignores_other_foods():
    game, [actor, owner], [_, owner_player] = scene(("SEED",), ())
    watcher = place(owner, F, make_bird(ability=ab.OtherGainsFoodCache(FI)), game=game)
    actor.gain_food_action(game)
    assert watcher.cached_food == 0 and owner_player.log == []


def test_other_gains_food_cache_triggers_once_per_action_however_much_is_gained():
    game, [actor, owner], [_, owner_player] = scene(("FISH", "FISH"), ("YES",))
    game.birdfeeder.dice = [FoodDie.FISH, FoodDie.FISH, FoodDie.WORM, FoodDie.SEED, FoodDie.FRUIT]
    watcher = place(owner, F, make_bird(ability=ab.OtherGainsFoodCache(FI)), game=game)
    for _ in range(2):
        place(actor, F)  # two forest birds: two food
    actor.gain_food_action(game)
    assert actor.food == [FI, FI]
    assert watcher.cached_food == 1 and len(owner_player.log) == 1
