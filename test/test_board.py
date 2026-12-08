"""Board and PlayerState: playing birds, the four actions, turn flow and end-of-game scoring."""

import pytest
from support import (
    BrownNoop,
    Probe,
    ScriptedPlayer,
    egg_sink,
    fill_row,
    hand,
    make_bird,
    make_game,
    names,
    place,
)

from wingspan.bird import Habitat, NestType
from wingspan.bonus import BonusCard
from wingspan.expansions.core import abilities
from wingspan.food import Food, SumFoodCost

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS
W, S, FR, FI, M = Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE


def solo(*script, **kwargs):
    player = ScriptedPlayer(*script, **kwargs)
    game, [state] = make_game(player)
    return game, state, player


# ---------------------------------------------------------------------------
# Board.can_play
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "birds, eggs, expected",
    [
        (0, 0, True),  # first bird is free
        (1, 0, False),  # second and third cost 1 egg
        (1, 1, True),
        (2, 0, False),
        (2, 1, True),
        (3, 1, False),  # fourth and fifth cost 2 eggs
        (3, 2, True),
        (4, 1, False),
        (4, 2, True),
        (5, 20, False),  # the row is full
    ],
)
def test_can_play_depends_on_row_length_and_total_eggs(birds, eggs, expected):
    _, state, _ = solo()
    fill_row(state, F, birds)
    egg_sink(state, G, eggs=eggs)
    assert state.board.can_play([F]) is expected


def test_eggs_anywhere_on_the_board_pay_for_a_bird():
    _, state, _ = solo()
    fill_row(state, F, 1)
    fill_row(state, G, 1)
    place(state, WET, make_bird(), eggs=1)
    assert state.board.can_play([F])


def test_can_play_with_several_habitats_needs_only_one_open_slot():
    _, state, _ = solo()
    fill_row(state, F, 5)
    assert not state.board.can_play([F])
    assert state.board.can_play([F, G])
    fill_row(state, G, 1)
    assert not state.board.can_play([F, G])
    egg_sink(state, WET, eggs=1)
    assert state.board.can_play([F, G])


def test_can_play_bird_needs_food_and_room():
    _, state, _ = solo()
    bird = make_bird(cost=SumFoodCost(S, S))
    assert not state.can_play_bird(bird)
    state.food = [S, S]
    assert state.can_play_bird(bird)
    fill_row(state, F, 1)
    assert not state.can_play_bird(bird)


# ---------------------------------------------------------------------------
# Eggs
# ---------------------------------------------------------------------------


def test_lay_egg_puts_the_egg_on_the_chosen_bird_and_returns_it():
    _, state, player = solo("B")
    a = place(state, F, make_bird("A"))
    b = place(state, F, make_bird("B"))
    assert state.board.lay_egg(player) is b
    assert (a.eggs, b.eggs) == (0, 1)


def test_lay_egg_skips_full_nests():
    _, state, player = solo()
    place(state, F, make_bird("FULL", nest_size=2), eggs=2)
    open_bird = place(state, F, make_bird("OPEN", nest_size=2), eggs=1)
    assert state.board.lay_egg(player) is open_bird  # only one option, so no decision
    assert open_bird.eggs == 2


def test_lay_egg_with_no_room_returns_none():
    _, state, player = solo()
    place(state, F, make_bird(nest_size=1), eggs=1)
    place(state, G, make_bird(nest=None, nest_size=0))
    assert state.board.lay_egg(player) is None
    assert state.board.num_eggs() == 1


def test_lay_egg_respects_conditions():
    _, state, player = solo()
    place(state, F, make_bird("BOWL", nest=NestType.BOWL))
    cavity = place(state, F, make_bird("CAVITY", nest=NestType.CAVITY))
    assert state.board.lay_egg(player, lambda bs: bs.bird.nest_type == NestType.CAVITY) is cavity
    assert state.board.lay_egg(player, lambda bs: False) is None


def test_lay_egg_offers_every_bird_with_room():
    _, state, player = solo("A")
    place(state, F, make_bird("A"))
    place(state, G, make_bird("B"))
    place(state, WET, make_bird("C", nest_size=0, nest=None))
    state.board.lay_egg(player)
    assert sorted(player.log[0][1]) == ["A", "B"]


def test_discard_egg_removes_one_egg_from_the_chosen_bird():
    _, state, player = solo("A")
    a = place(state, F, make_bird("A"), eggs=2)
    b = place(state, F, make_bird("B"), eggs=1)
    state.board.discard_egg(player)
    assert (a.eggs, b.eggs) == (1, 1)


def test_discard_egg_only_offers_birds_with_eggs():
    _, state, player = solo("B")
    place(state, F, make_bird("A"))
    place(state, F, make_bird("B"), eggs=1)
    place(state, F, make_bird("C"), eggs=3)
    state.board.discard_egg(player)
    assert sorted(player.log[0][1]) == ["B", "C"]


def test_discard_egg_asserts_when_no_egg_qualifies():
    _, state, player = solo()
    a = place(state, F, make_bird("A"), eggs=1)
    with pytest.raises(AssertionError):
        state.board.discard_egg(player, lambda bs: bs is not a)
    assert a.eggs == 1


def test_discard_egg_asserts_when_there_are_no_eggs():
    _, state, player = solo()
    place(state, F, make_bird("A"))
    with pytest.raises(AssertionError):
        state.board.discard_egg(player)


def test_num_eggs_and_all_birds_span_every_row():
    _, state, _ = solo()
    place(state, F, eggs=1)
    place(state, G, eggs=2)
    place(state, WET, eggs=3)
    assert state.board.num_eggs() == 6
    assert len(state.board.all_birds()) == 3


def test_habitat_of_finds_the_row_and_rejects_strangers():
    _, state, _ = solo()
    bird_state = place(state, G)
    assert state.board.habitat_of(bird_state) == G
    stranger = place(solo()[1], G)
    with pytest.raises(ValueError):
        state.board.habitat_of(stranger)


# ---------------------------------------------------------------------------
# Playing a bird
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("birds_already, eggs_paid", [(0, 0), (1, 1), (2, 1), (3, 2), (4, 2)])
def test_play_bird_pays_the_egg_cost_for_the_column(birds_already, eggs_paid):
    game, state, _player = solo()
    fill_row(state, F, birds_already)
    sink = egg_sink(state, WET, eggs=5)
    [bird] = hand(state, make_bird("NEW", ability=BrownNoop()))
    state.play_bird(bird, game)
    assert sink.eggs == 5 - eggs_paid
    assert len(state.board.rows[F]) == birds_already + 1


def test_play_bird_moves_it_from_hand_to_the_end_of_the_row():
    game, state, _ = solo()
    first = place(state, F)
    [bird, _other] = hand(state, make_bird("NEW", ability=BrownNoop()), "OTHER")
    egg_sink(state, WET, eggs=1)
    state.play_bird(bird, game)
    assert names(state.birds_in_hand) == ["OTHER"]
    assert state.board.rows[F][0] is first
    assert state.board.rows[F][1].bird is bird
    assert state.board.rows[F][1].eggs == 0


def test_play_bird_pays_its_food_cost():
    game, state, _ = solo()
    state.food = [S, S, W]
    [bird] = hand(state, make_bird(cost=SumFoodCost(S, S), ability=BrownNoop()))
    state.play_bird(bird, game)
    assert state.food == [W]


def test_play_bird_asks_for_a_habitat_when_there_is_a_choice():
    game, state, player = solo("GRASSLAND")
    [bird] = hand(state, make_bird(habitats=[F, G], ability=BrownNoop()))
    state.play_bird(bird, game)
    assert sorted(player.log[0][1]) == ["FOREST", "GRASSLAND"]
    assert len(state.board.rows[G]) == 1 and not state.board.rows[F]


def test_play_bird_only_offers_habitats_the_player_can_afford():
    game, state, _player = solo()
    fill_row(state, F, 5)
    [bird] = hand(state, make_bird(habitats=[F, G], ability=BrownNoop()))
    state.play_bird(bird, game)  # no decision needed: the forest is full
    assert len(state.board.rows[G]) == 1


def test_play_bird_can_be_forced_into_a_habitat():
    game, state, _ = solo()
    [bird] = hand(state, make_bird(habitats=[F, G], ability=BrownNoop()))
    state.play_bird(bird, game, force_habitat=G)
    assert len(state.board.rows[G]) == 1


def test_play_bird_cannot_be_forced_into_an_illegal_habitat():
    game, state, _ = solo()
    [bird] = hand(state, make_bird(habitats=[F], ability=BrownNoop()))
    with pytest.raises(AssertionError):
        state.play_bird(bird, game, force_habitat=G)


def test_white_power_is_optional_when_playing():
    game, state, _player = solo("YES", "NO")
    [first, second] = hand(
        state, make_bird(ability=abilities.GainThreeFromSupply(S)), make_bird(ability=abilities.GainThreeFromSupply(W))
    )
    egg_sink(state, WET, eggs=1)
    state.play_bird(first, game)
    state.play_bird(second, game)
    assert state.food == [S, S, S]


def test_brown_power_does_not_trigger_when_played():
    game, state, _ = solo()
    record = []
    [bird] = hand(state, make_bird(ability=Probe("X", record)))
    state.play_bird(bird, game)
    assert record == []


def test_playing_a_pink_bird_registers_it_without_triggering_itself():
    game, state, _player = solo()
    [bird] = hand(state, make_bird(ability=abilities.OtherPlaysBirdGainFood(F, S)))
    state.play_bird(bird, game)
    assert state.food == []
    [(registered, owner)] = game.on_bird_played_in[F].registered_birds
    assert registered.bird is bird and owner is state
    assert game.on_bird_played_in[G].registered_birds == []


def test_playing_a_bird_triggers_pink_powers_for_that_habitat_only():
    watcher = ScriptedPlayer("YES", "YES", name="watcher")
    game, [actor, owner] = make_game(ScriptedPlayer(name="actor"), watcher)
    place(owner, F, make_bird(ability=abilities.OtherPlaysBirdGainFood(F, S)), game=game)
    place(owner, G, make_bird(ability=abilities.OtherPlaysBirdGainFood(G, FR)), game=game)
    [in_forest, in_grassland] = hand(
        actor, make_bird(habitats=[F], ability=BrownNoop()), make_bird(habitats=[G], ability=BrownNoop())
    )
    actor.play_bird(in_forest, game)
    assert owner.food == [S]
    assert len(watcher.log) == 1
    actor.play_bird(in_grassland, game)
    assert owner.food == [S, FR]
    assert len(watcher.log) == 2


# ---------------------------------------------------------------------------
# Hand management
# ---------------------------------------------------------------------------


def test_discard_bird_moves_the_chosen_card_to_the_discard_pile():
    game, state, _ = solo("KEEP-NOT")
    hand(state, "KEEP", "KEEP-NOT")
    state.discard_bird(game)
    assert names(state.birds_in_hand) == ["KEEP"]
    assert names(game.discarded_birds) == ["KEEP-NOT"]


def test_tuck_from_hand_moves_a_card_behind_the_bird():
    _, state, _ = solo("B")
    hand(state, "A", "B")
    bird_state = place(state, F)
    state.tuck_from_hand(bird_state)
    assert names(state.birds_in_hand) == ["A"]
    assert bird_state.tucked_cards == 1


def test_tuck_from_an_empty_hand_asserts():
    _, state, _ = solo()
    bird_state = place(state, F)
    with pytest.raises(AssertionError):
        state.tuck_from_hand(bird_state)
    assert bird_state.tucked_cards == 0


def test_discard_food_removes_the_chosen_type_once():
    _, state, player = solo("SEED")
    state.food = [S, S, W]
    state.discard_food()
    assert sorted(f.name for f in state.food) == ["SEED", "WORM"]
    assert sorted(player.log[0][1]) == ["SEED", "WORM"]


# ---------------------------------------------------------------------------
# Gain food action
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("forest_birds, food_gained", [(0, 1), (1, 1), (2, 2), (3, 2), (4, 3), (5, 3)])
def test_gain_food_action_amount_by_column(forest_birds, food_gained):
    game, state, player = solo(*["WORM", "SEED", "FRUIT", "FISH"][:food_gained])
    fill_row(state, F, forest_birds)
    state.gain_food_action(game)
    assert state.food == [W, S, FR, FI][:food_gained]
    player.assert_script_used()
    assert len(game.birdfeeder.dice) == 5 - food_gained


def test_gain_food_action_can_discard_a_bird_for_an_extra_food():
    game, state, _player = solo("WORM", "YES", "SEED")
    fill_row(state, F, 1)
    hand(state, "SPARE")
    state.gain_food_action(game)
    assert state.food == [W, S]
    assert names(game.discarded_birds) == ["SPARE"]
    assert state.birds_in_hand == []


def test_gain_food_action_extra_food_can_be_declined():
    game, state, _player = solo("WORM", "SEED", "NO")
    fill_row(state, F, 3)
    hand(state, "SPARE")
    state.gain_food_action(game)
    assert state.food == [W, S]
    assert names(state.birds_in_hand) == ["SPARE"]
    assert game.discarded_birds == []


def test_gain_food_action_extra_food_only_offered_with_an_odd_number_of_birds_and_a_card():
    game, state, _ = solo("WORM", "SEED")
    fill_row(state, F, 2)
    hand(state, "SPARE")
    state.gain_food_action(game)  # an offer here would hit an empty script
    game, state, _ = solo("WORM")
    fill_row(state, F, 1)
    state.gain_food_action(game)  # no card in hand, so no offer


def test_gain_food_action_activates_forest_powers_right_to_left_after_gaining():
    record = []
    game, state, player = solo("WORM", "SEED", "FRUIT", "YES", "NO", "YES")  # 4 birds in forest: 3 food
    place(state, F, make_bird("A", ability=Probe("A", record)))
    place(state, F, make_bird("B", ability=Probe("B", record)))
    place(state, F, make_bird("C", ability=Probe("C", record)))
    place(state, F, make_bird("D"))  # white power: never offered
    state.gain_food_action(game)
    assert record == ["C", "A"]
    assert [p for p in player.prompts if p.startswith("Activate")] == [
        "Activate C ability?",
        "Activate B ability?",
        "Activate A ability?",
    ]
    assert len(state.food) == 3


def test_brown_powers_in_other_habitats_do_not_activate():
    record = []
    game, state, _ = solo("WORM")
    place(state, G, make_bird(habitats=[G], ability=Probe("G", record)))
    state.gain_food_action(game)
    assert record == []


# ---------------------------------------------------------------------------
# Lay eggs action
# ---------------------------------------------------------------------------


def grassland_birds_without_nests(state, count):
    return [place(state, G, make_bird(habitats=[G], nest=None, nest_size=0)) for _ in range(count)]


@pytest.mark.parametrize("grassland_birds, eggs_laid", [(0, 2), (1, 2), (2, 3), (3, 3), (4, 4), (5, 4)])
def test_lay_eggs_action_amount_by_column(grassland_birds, eggs_laid):
    game, state, _ = solo()
    grassland_birds_without_nests(state, grassland_birds)
    sink = egg_sink(state, WET)
    state.lay_eggs_action(game)
    assert sink.eggs == eggs_laid


def test_lay_eggs_action_can_spend_food_for_an_extra_egg():
    game, state, _ = solo("YES")
    grassland_birds_without_nests(state, 1)
    sink = egg_sink(state, WET)
    state.food = [S]
    state.lay_eggs_action(game)
    assert sink.eggs == 3
    assert state.food == []


def test_lay_eggs_action_extra_egg_can_be_declined():
    game, state, _ = solo("NO")
    grassland_birds_without_nests(state, 1)
    sink = egg_sink(state, WET)
    state.food = [S]
    state.lay_eggs_action(game)
    assert sink.eggs == 2
    assert state.food == [S]


def test_lay_eggs_action_no_extra_egg_offer_without_food_or_with_even_column():
    game, state, _ = solo()
    grassland_birds_without_nests(state, 1)
    egg_sink(state, WET)
    state.lay_eggs_action(game)  # odd column but no food: no offer
    game, state, _ = solo()
    grassland_birds_without_nests(state, 2)
    egg_sink(state, WET)
    state.food = [S]
    state.lay_eggs_action(game)  # even column: no offer


def test_lay_eggs_action_spreads_eggs_by_player_choice_and_stops_at_nest_size():
    game, state, player = solo("A", "B")  # the third egg has only one place to go
    a = place(state, F, make_bird("A", nest_size=2))
    b = place(state, F, make_bird("B", nest_size=1))
    fill_row(state, G, 2, nest=None, nest_size=0)
    state.lay_eggs_action(game)  # 3 eggs
    assert (a.eggs, b.eggs) == (2, 1)
    player.assert_script_used()


def test_lay_eggs_action_with_no_room_for_eggs_still_completes():
    game, state, _ = solo()
    state.lay_eggs_action(game)
    assert state.board.num_eggs() == 0


def test_lay_eggs_action_activates_grassland_powers():
    record = []
    game, state, _player = solo("YES")
    place(state, G, make_bird(habitats=[G], nest=None, nest_size=0, ability=Probe("G", record)))
    state.lay_eggs_action(game)
    assert record == ["G"]


# ---------------------------------------------------------------------------
# Draw bird cards action
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("wetland_birds, cards", [(0, 1), (1, 1), (2, 2), (3, 2), (4, 3), (5, 3)])
def test_draw_bird_cards_action_amount_by_column(wetland_birds, cards):
    game, state, _player = solo(default="DRAW_FROM_DECK")
    fill_row(state, WET, wetland_birds)
    state.draw_bird_cards_action(game)
    assert names(state.birds_in_hand) == [f"DECK-{i}" for i in range(cards)]


def test_draw_bird_cards_action_can_take_from_the_tray():
    game, state, _ = solo("TRAY-1")
    state.draw_bird_cards_action(game)
    assert names(state.birds_in_hand) == ["TRAY-1"]
    assert names(game.bird_tray) == ["TRAY-0", "TRAY-2"]


def test_draw_bird_cards_action_offers_the_tray_and_the_deck():
    game, state, player = solo("DRAW_FROM_DECK")
    state.draw_bird_cards_action(game)
    assert sorted(player.log[0][1]) == ["DRAW_FROM_DECK", "TRAY-0", "TRAY-1", "TRAY-2"]


def test_draw_bird_cards_action_can_discard_an_egg_for_an_extra_card():
    game, state, _ = solo("DRAW_FROM_DECK", "YES", "DRAW_FROM_DECK")
    fill_row(state, WET, 1)
    sink = egg_sink(state, F, eggs=1)
    state.draw_bird_cards_action(game)
    assert names(state.birds_in_hand) == ["DECK-0", "DECK-1"]
    assert sink.eggs == 0


def test_draw_bird_cards_action_extra_card_can_be_declined():
    game, state, _ = solo("DRAW_FROM_DECK", "NO")
    fill_row(state, WET, 1)
    sink = egg_sink(state, F, eggs=1)
    state.draw_bird_cards_action(game)
    assert names(state.birds_in_hand) == ["DECK-0"]
    assert sink.eggs == 1


def test_draw_bird_cards_action_no_extra_offer_without_eggs():
    game, state, _ = solo("DRAW_FROM_DECK")
    fill_row(state, WET, 1)
    state.draw_bird_cards_action(game)


def test_draw_bird_cards_action_activates_wetland_powers():
    record = []
    game, state, _ = solo("DRAW_FROM_DECK", "YES")
    place(state, WET, make_bird(habitats=[WET], ability=Probe("W", record)))
    state.draw_bird_cards_action(game)
    assert record == ["W"]


# ---------------------------------------------------------------------------
# Turn flow
# ---------------------------------------------------------------------------


def test_take_turn_offers_only_affordable_birds():
    game, state, player = solo("PLAY_A_BIRD", "CHEAP")
    hand(
        state,
        make_bird("CHEAP"),
        make_bird("CHEAP2"),
        make_bird("PRICEY", cost=SumFoodCost(Food.FISH, Food.FISH, Food.FISH)),
    )
    state.take_turn(game)
    # Nothing on the board yet, so there are no eggs to lay; the unaffordable bird is not offered
    assert player.log == [
        ("Choose an action", ["PLAY_A_BIRD", "GAIN_FOOD", "DRAW_BIRD_CARDS"]),
        ("Choose a bird to play", ["CHEAP", "CHEAP2"]),
    ]


def test_take_turn_can_play_a_bird_instead_of_an_action():
    game, state, _ = solo("PLAY_A_BIRD")
    hand(state, make_bird("CHEAP", ability=BrownNoop()))
    state.take_turn(game)
    assert names(b.bird for b in state.board.rows[F]) == ["CHEAP"]
    assert state.actions_left == 7


def test_take_turn_uses_up_an_action_and_refills_the_tray():
    game, state, _ = solo("DRAW_BIRD_CARDS", "TRAY-0")
    state.take_turn(game)
    assert state.actions_left == 7
    assert names(game.bird_tray) == ["TRAY-1", "TRAY-2", "DECK-0"]


def test_take_turn_without_actions_is_an_error():
    game, state, _ = solo()
    state.actions_left = 0
    with pytest.raises(AssertionError):
        state.take_turn(game)


def test_take_turn_discards_end_of_turn_cards():
    game, state, _ = solo("LAY_EGGS", "B", "C")
    place(state, F, make_bird(nest=None))
    hand(state, "A", "B", "C")
    state.end_of_turn_discards = 2
    state.take_turn(game)
    assert names(state.birds_in_hand) == ["A"]
    assert sorted(names(game.discarded_birds)) == ["B", "C"]
    assert state.end_of_turn_discards == 0


def test_take_turn_end_of_turn_discards_stop_when_the_hand_runs_out():
    game, state, _ = solo("LAY_EGGS")
    place(state, F, make_bird(nest=None))
    hand(state, "A")
    state.end_of_turn_discards = 3
    state.take_turn(game)
    assert state.birds_in_hand == []
    assert state.end_of_turn_discards == 0


def test_pink_powers_are_off_during_the_owners_turn_and_back_on_after():
    seen = []

    def check_pink(_prompt, options):
        seen.append([bs.pink_available for bs in state.board.all_birds()])
        return options[0]

    game, state, _ = solo("GAIN_FOOD", check_pink)
    place(state, F, make_bird(ability=abilities.Scavenge()), game=game)
    place(state, G, make_bird(ability=abilities.Scavenge()), game=game)
    state.take_turn(game)
    assert seen == [[False, False]]
    assert all(bs.pink_available for bs in state.board.all_birds())


def test_taking_a_turn_leaves_other_players_pink_availability_alone():
    other = ScriptedPlayer(name="other")
    game, [state, other_state] = make_game(ScriptedPlayer("DRAW_BIRD_CARDS", "TRAY-0"), other)
    bird_state = place(other_state, F, make_bird(ability=abilities.Scavenge()), game=game)
    state.take_turn(game)
    assert bird_state.pink_available


def test_pink_birds_are_not_available_until_their_owner_finishes_a_turn():
    game, state, _ = solo("LAY_EGGS")
    [bird] = hand(state, make_bird(ability=abilities.Scavenge()))
    state.play_bird(bird, game)
    [bird_state] = state.board.all_birds()
    assert not bird_state.pink_available
    state.take_turn(game)
    assert bird_state.pink_available


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


class FixedBonus(BonusCard):
    def __init__(self, points):
        self.points = points

    def description(self):
        return "fixed"

    def score(self, player_state):
        return self.points


def test_end_of_game_score_adds_up_every_source():
    _, state, _ = solo()
    place(state, F, make_bird(points=3), eggs=2, tucked_cards=1, cached_food=1)
    place(state, G, make_bird(points=4), eggs=1, tucked_cards=1)
    state.bonus_cards = [FixedBonus(5), FixedBonus(2)]
    state.end_of_round_scores = [4, 2, 0, 3]
    # birds 7 + bonus 7 + round goals 9 + eggs 3 + tucked 2 + cached 1
    assert state.end_of_game_score() == 29


def test_end_of_game_score_of_an_empty_player_is_zero():
    _, state, _ = solo()
    assert state.end_of_game_score() == 0


def test_cards_in_hand_and_food_are_worth_nothing():
    _, state, _ = solo()
    hand(state, "A", "B")
    state.food = [S, W]
    assert state.end_of_game_score() == 0
