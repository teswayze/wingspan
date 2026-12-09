"""GameState: setup, decks and trays, round and game flow, and whole-game invariants."""

import random
import types

import pytest
from support import ScriptedPlayer, make_bird, make_game, names, place

from wingspan.bird import Habitat, NestType
from wingspan.bonus import BonusCard
from wingspan.bots.random import RandomBot
from wingspan.expansions import core
from wingspan.expansions.core import abilities
from wingspan.expansions.core.goal_tiles import GOAL_TILES, TotalBirds
from wingspan.food import Food
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import Player

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS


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


def fake_expansion(num_birds=40, num_bonus=10):
    return types.SimpleNamespace(
        BIRDS=[make_bird(f"DECK-{i}") for i in range(num_birds)],
        GOAL_TILES=GOAL_TILES,
        BONUS_CARDS=[Bonus(f"BONUS-{i}") for i in range(num_bonus)],
    )


# ---------------------------------------------------------------------------
# Decks and tray
# ---------------------------------------------------------------------------


def test_refill_bird_tray_tops_up_to_three():
    game, _ = make_game()
    game.bird_tray = [make_bird("KEEP")]
    game.refill_bird_tray()
    assert names(game.bird_tray) == ["KEEP", "DECK-0", "DECK-1"]
    game.refill_bird_tray()
    assert len(game.bird_tray) == 3


def test_drawing_from_an_empty_deck_reshuffles_the_discard_pile():
    game, _ = make_game()
    game.bird_deck = []
    game.discarded_birds = [make_bird(f"OLD-{i}") for i in range(4)]
    drawn = game.draw_bird_from_deck()
    assert drawn.name.startswith("OLD-")
    assert len(game.bird_deck) == 3
    assert game.discarded_birds == []
    assert sorted(names(game.bird_deck) + [drawn.name]) == [f"OLD-{i}" for i in range(4)]


def test_draw_bird_from_the_deck_takes_the_top_card():
    player = ScriptedPlayer("DRAW_FROM_DECK")
    game, _ = make_game(player)
    assert game.draw_bird(player).name == "DECK-0"
    assert game.draw_bird(ScriptedPlayer("DRAW_FROM_DECK")).name == "DECK-1"
    assert len(game.bird_tray) == 3


def test_draw_bird_from_the_tray_removes_that_card():
    player = ScriptedPlayer("TRAY-2")
    game, _ = make_game(player)
    assert game.draw_bird(player).name == "TRAY-2"
    assert names(game.bird_tray) == ["TRAY-0", "TRAY-1"]


def test_draw_bird_with_an_empty_tray_goes_straight_to_the_deck():
    player = ScriptedPlayer()
    game, _ = make_game(player)
    game.bird_tray = []
    assert game.draw_bird(player).name == "DECK-0"


def test_player_order_starting_with_rotates_without_changing_the_table():
    game, states = make_game(ScriptedPlayer(), ScriptedPlayer(), ScriptedPlayer())
    a, b, c = states
    assert game.player_order_starting_with(b) == [b, c, a]
    assert game.player_order_starting_with(a) == [a, b, c]
    assert game.player_states == [a, b, c]


def test_player_order_rejects_strangers():
    game, _ = make_game(ScriptedPlayer())
    other = make_game(ScriptedPlayer())[1][0]
    with pytest.raises(AssertionError):
        game.player_order_starting_with(other)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


def keep_birds_discard_food_and_first_bonus():
    """Script for a starting player: discard all five food, keep five birds, keep the first bonus card."""
    return [Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE, lambda _p, options: options[0]]


def keep_food_discard_birds_and_first_bonus():
    def discard_a_bird(_prompt, options):
        return next(o for o in options if o.startswith("DECK-"))

    return [discard_a_bird] * 5 + [lambda _p, options: options[0]]


def test_setup_deals_the_starting_hands():
    keeper = ScriptedPlayer(*keep_birds_discard_food_and_first_bonus(), name="keeper")
    hoarder = ScriptedPlayer(*keep_food_discard_birds_and_first_bonus(), name="hoarder")
    game = GameState()
    game.setup([keeper, hoarder], [fake_expansion()], GoalBoardColor.GREEN)
    keeper.assert_script_used()
    hoarder.assert_script_used()

    states = {state.player.name(): state for state in game.player_states}
    assert len(states["keeper"].birds_in_hand) == 5 and states["keeper"].food == []
    assert len(states["hoarder"].birds_in_hand) == 0
    assert sorted(f.name for f in states["hoarder"].food) == ["FISH", "FRUIT", "MOUSE", "SEED", "WORM"]
    for state in states.values():
        assert len(state.bonus_cards) == 1
        assert state.actions_left == 8
        assert state.board.all_birds() == []
        assert state.end_of_round_scores == []


def test_setup_discards_go_to_the_discard_pile_and_cards_are_conserved():
    players: list[Player] = [ScriptedPlayer(*keep_food_discard_birds_and_first_bonus()) for _ in range(3)]
    game = GameState()
    game.setup(players, [fake_expansion(num_birds=60)], GoalBoardColor.BLUE)
    assert len(game.discarded_birds) == 15
    in_hands = sum(len(s.birds_in_hand) for s in game.player_states)
    assert len(game.bird_deck) + len(game.bird_tray) + len(game.discarded_birds) + in_hands == 60
    assert len(game.bonus_deck) == 10 - 6 and sum(len(s.bonus_cards) for s in game.player_states) == 3
    assert len(game.discarded_bonus_cards) == 3
    held = sum(len(s.bonus_cards) for s in game.player_states)
    assert len(game.bonus_deck) + len(game.discarded_bonus_cards) + held == 10


def test_the_bonus_deck_is_replaced_by_the_discards_when_it_runs_out():
    game, _ = make_game(ScriptedPlayer())
    card_a, card_b = Bonus("A"), Bonus("B")
    game.bonus_deck = [card_a]
    game.discarded_bonus_cards = [card_b]
    assert game.draw_bonus_card_from_deck() is card_a
    assert game.discarded_bonus_cards == [card_b]  # not touched while the deck has cards
    assert game.draw_bonus_card_from_deck() is card_b
    assert game.bonus_deck == [] and game.discarded_bonus_cards == []


def test_drawing_a_bonus_card_with_nothing_left_is_an_error():
    game, _ = make_game(ScriptedPlayer())
    game.bonus_deck = []
    with pytest.raises(IndexError):
        game.draw_bonus_card_from_deck()


def test_the_discard_pile_for_bonus_cards_starts_empty_and_is_not_shared_between_games():
    one, two = GameState(), GameState()
    one.discarded_bonus_cards.append(Bonus("A"))
    assert two.discarded_bonus_cards == []


def test_setup_offers_only_legal_discards():
    seen = []

    def pick_first(_prompt, options):
        seen.append(list(options))
        return options[0]

    player = ScriptedPlayer(default=pick_first)
    game = GameState()
    game.setup([player], [fake_expansion()], GoalBoardColor.BLUE)
    first = seen[0]
    assert {"WORM", "SEED", "FRUIT", "FISH", "MOUSE"} <= set(first)
    assert sum(o.startswith("DECK-") for o in first) == 5
    assert sum(o.startswith("BONUS-") for o in first) == 2
    # five foods go first (they head the list), then only the two bonus cards remain to choose between
    assert len(seen) == 6
    assert len(seen[-1]) == 2 and all(o.startswith("BONUS-") for o in seen[-1])
    [state] = game.player_states
    assert state.food == [] and len(state.birds_in_hand) == 5 and len(state.bonus_cards) == 1


def test_setup_chooses_four_distinct_goals_and_starts_in_round_one():
    game = GameState()
    game.setup(
        [ScriptedPlayer(*keep_birds_discard_food_and_first_bonus()) for _ in range(2)],
        [fake_expansion()],
        GoalBoardColor.GREEN,
    )
    assert len(game.end_of_round_goals) == 4
    assert game.current_round == 1
    assert game.goal_board_color == GoalBoardColor.GREEN
    all_goals = [side for tile in GOAL_TILES for side in (tile.front, tile.back)]
    assert all(any(goal is g for g in all_goals) for goal in game.end_of_round_goals)
    tiles_used = {
        next(i for i, t in enumerate(GOAL_TILES) if goal in (t.front, t.back)) for goal in game.end_of_round_goals
    }
    assert len(tiles_used) == 4  # never both sides of one tile


def test_setup_fills_the_tray_and_uses_every_expansions_cards():
    first, second = fake_expansion(num_birds=10), fake_expansion(num_birds=10)
    for i, bird in enumerate(second.BIRDS):
        bird.name = f"SECOND-{i}"
    for i, bonus in enumerate(second.BONUS_CARDS):
        bonus.label = f"BONUS2-{i}"
    game = GameState()
    game.setup([ScriptedPlayer(*keep_birds_discard_food_and_first_bonus())], [first, second], GoalBoardColor.BLUE)
    cards = game.bird_deck + game.bird_tray + game.player_states[0].birds_in_hand + game.discarded_birds
    assert len(cards) == 20
    assert any(c.name.startswith("SECOND-") for c in cards)
    assert len(game.bird_tray) == 3


def test_setup_can_be_run_on_a_fresh_game_state_repeatedly():
    for _ in range(3):
        game = GameState()
        game.setup([ScriptedPlayer(*keep_birds_discard_food_and_first_bonus())], [core], GoalBoardColor.BLUE)
        assert len(game.bird_deck) + len(game.bird_tray) + 5 == len(core.BIRDS)


def test_games_do_not_share_trigger_registrations():
    one, two = GameState(), GameState()
    assert one.on_lay_eggs_action is not two.on_lay_eggs_action
    assert one.on_bird_played_in[F] is not two.on_bird_played_in[F]


# ---------------------------------------------------------------------------
# Round and game flow
# ---------------------------------------------------------------------------


def lay_eggs_forever(journal=None, name="P"):
    """Lays eggs when it can, otherwise takes the first option offered (usually gaining food on an empty board)."""
    return ScriptedPlayer(
        default=lambda _p, options: "LAY_EGGS" if "LAY_EGGS" in options else options[0], name=name, journal=journal
    )


def turns(journal):
    """Who took each turn, in order (one entry per 'Choose an action' decision)."""
    return [name for name, prompt in journal if prompt == "Choose an action"]


def test_a_round_gives_each_player_the_right_number_of_turns_in_order():
    journal = []
    game, states = make_game(lay_eggs_forever(journal, "A"), lay_eggs_forever(journal, "B"))
    game.end_of_round_goals = [TotalBirds()] * 4
    game.play_round()
    assert turns(journal) == ["A", "B"] * 8
    assert game.current_round == 2
    assert [s.actions_left for s in states] == [7, 7]


def test_after_round_one_the_next_round_begins_with_seven_actions_and_a_rotated_table():
    game, [a, b, c] = make_game(lay_eggs_forever(), lay_eggs_forever(), lay_eggs_forever())
    game.end_of_round_goals = [TotalBirds()] * 4
    game.play_round()
    assert game.current_round == 2
    assert [s.actions_left for s in game.player_states] == [7, 7, 7]
    assert game.player_states == [b, c, a]


@pytest.mark.parametrize("round_number, actions", [(1, 8), (2, 7), (3, 6), (4, 5)])
def test_each_round_has_one_fewer_turn(round_number, actions):
    journal = []
    game, _ = make_game(lay_eggs_forever(journal), lay_eggs_forever(journal))
    game.end_of_round_goals = [TotalBirds()] * 4
    game.current_round = round_number
    for state in game.player_states:
        state.actions_left = 9 - round_number
    game.play_round()
    assert len(turns(journal)) == 2 * actions


def test_round_end_scores_the_goal_for_that_round_only():
    game, [a, b] = make_game(lay_eggs_forever(), lay_eggs_forever())
    place(a, F)
    place(a, F)
    place(b, F)
    game.goal_board_color = GoalBoardColor.GREEN
    game.end_of_round_goals = [TotalBirds()] * 4
    game.play_round()
    assert a.end_of_round_scores == [4] and b.end_of_round_scores == [1]


def test_round_end_resets_the_bird_tray():
    game, _ = make_game(lay_eggs_forever(), lay_eggs_forever())
    game.end_of_round_goals = [TotalBirds()] * 4
    old_tray = list(game.bird_tray)
    game.play_round()
    assert len(game.bird_tray) == 3
    assert all(bird not in game.bird_tray for bird in old_tray)


def test_round_end_discards_the_old_tray_rather_than_losing_it():
    game, _ = make_game(lay_eggs_forever(), lay_eggs_forever())
    game.end_of_round_goals = [TotalBirds()] * 4
    old_tray = list(game.bird_tray)
    game.play_round()
    assert all(bird in game.discarded_birds for bird in old_tray)


def test_the_last_round_does_not_rotate_or_advance():
    game, [a, b] = make_game(lay_eggs_forever(), lay_eggs_forever())
    game.end_of_round_goals = [TotalBirds()] * 4
    game.current_round = 4
    for state in game.player_states:
        state.actions_left = 5
    game.play_round()
    assert game.current_round == 4
    assert game.player_states == [a, b]


def test_a_full_game_runs_four_rounds_and_scores_four_goals():
    journal = []
    game, states = make_game(lay_eggs_forever(journal, "A"), lay_eggs_forever(journal, "B"))
    game.end_of_round_goals = [TotalBirds()] * 4
    game.play_game()
    assert len(turns(journal)) == 2 * (8 + 7 + 6 + 5)
    assert all(s.actions_left == 0 for s in states)
    assert all(len(s.end_of_round_scores) == 4 for s in states)
    assert game.current_round == 4


def test_play_round_asserts_when_a_player_has_no_actions_left():
    game, [_a, b] = make_game(lay_eggs_forever(), lay_eggs_forever())
    game.end_of_round_goals = [TotalBirds()] * 4
    b.actions_left = 0
    with pytest.raises(AssertionError):
        game.play_round()


def test_pink_powers_trigger_during_another_players_turn_and_reset_after_the_owners_turn():
    def actor_script(_prompt, options):
        return "LAY_EGGS" if "LAY_EGGS" in options else options[0]

    def owner_script(_prompt, options):
        return "YES" if "YES" in options else ("DRAW_FROM_DECK" if "DRAW_FROM_DECK" in options else "DRAW_BIRD_CARDS")

    owner_player = ScriptedPlayer(default=owner_script)
    game, [actor, owner] = make_game(ScriptedPlayer(default=actor_script), owner_player)
    place(actor, F, make_bird(nest=None))
    parasite = place(owner, F, make_bird(ability=abilities.BroodParasite(NestType.BOWL), nest_size=6), game=game)
    nest = place(owner, F, make_bird(nest=NestType.BOWL, nest_size=3))
    actor.actions_left = owner.actions_left = 1
    game.end_of_round_goals = [TotalBirds()] * 4
    game.play_round()
    assert (parasite.eggs, nest.eggs) == (0, 1)  # laid on the other bowl bird, not on the parasite itself
    assert sum(p.startswith("Activate") for p in owner_player.prompts) == 1  # the owner's own turn did not trigger it
    assert parasite.pink_available  # re-armed once the owner finished a turn


# ---------------------------------------------------------------------------
# Whole games
# ---------------------------------------------------------------------------


def play_random_game(num_players: int) -> GameState:
    game = GameState()
    game.setup([RandomBot() for _ in range(num_players)], [core], GoalBoardColor.GREEN)
    game.play_game()
    return game


@pytest.mark.parametrize("num_players", [2, 3, 4, 5])
def test_random_games_keep_every_state_invariant(num_players):
    random.seed(num_players)
    for _ in range(15):
        game = play_random_game(num_players)
        board_birds = [bs for s in game.player_states for bs in s.board.all_birds()]
        assert all(0 <= bs.eggs <= bs.bird.nest_size for bs in board_birds)
        assert all(bs.cached_food >= 0 and bs.tucked_cards >= 0 for bs in board_birds)
        assert all(len(row) <= 5 for s in game.player_states for row in s.board.rows.values())
        assert all(s.actions_left == 0 and len(s.end_of_round_scores) == 4 for s in game.player_states)
        assert all(points >= 0 for s in game.player_states for points in s.end_of_round_scores)
        assert all(s.end_of_game_score() > 0 for s in game.player_states)
        # Every habitat row only holds birds that can live there
        for s in game.player_states:
            for habitat, row in s.board.rows.items():
                assert all(habitat in bs.bird.habitats for bs in row), habitat
        # No bird card is in two places at once
        board = [bs.bird for bs in board_birds]
        hands = [b for s in game.player_states for b in s.birds_in_hand]
        everywhere = game.bird_deck + game.bird_tray + game.discarded_birds + hands + board
        assert len({id(b) for b in everywhere}) == len(everywhere)


@pytest.mark.parametrize("num_players", [2, 3, 4, 5])
def test_random_games_never_lose_bird_cards(num_players):
    """Deck + tray + discards + hands + boards + tucked cards is always the whole 180-card set."""
    random.seed(100 + num_players)
    for _ in range(15):
        game = play_random_game(num_players)
        board_birds = [bs for s in game.player_states for bs in s.board.all_birds()]
        total = (
            len(game.bird_deck)
            + len(game.bird_tray)
            + len(game.discarded_birds)
            + sum(len(s.birds_in_hand) for s in game.player_states)
            + len(board_birds)
            + sum(bs.tucked_cards for bs in board_birds)
        )
        assert total == len(core.BIRDS)
