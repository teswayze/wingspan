import random

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.bots.matchup import _play_game, by_value, game_score, make_player, unique_names
from wingspan.bots.random_bot import RandomBot
from wingspan.bots.value_bot import ValueBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor


def test_unique_names_only_touches_repeats():
    assert unique_names(["random", "monte-carlo-5"]) == ["random", "monte-carlo-5"]
    assert unique_names(["random", "random", "monte-carlo-5"]) == ["random (1)", "random (2)", "monte-carlo-5"]


def test_make_player_parses_the_rollout_count():
    assert isinstance(make_player("random", "r"), RandomBot)
    bot = make_player("monte-carlo-7", "m")
    assert isinstance(bot, ForkMonteCarloBot) and bot.rollouts_per_option == 7
    assert bot.rollout_player is ValueBot
    plain, full = make_player("value-no-abilities", "v"), make_player("value", "v")
    assert isinstance(plain, ValueBot) and not plain.use_abilities
    assert isinstance(full, ValueBot) and full.use_abilities
    bot = make_player("monte-carlo-random-3", "m")
    assert isinstance(bot, ForkMonteCarloBot) and bot.rollouts_per_option == 3
    assert bot.rollout_player is RandomBot


def test_by_value_ranks_by_the_number_not_the_name():
    assert list(by_value({"a": 1, "b": 3, "c": 2})) == ["b", "c", "a"]


def test_a_mirror_match_reports_a_score_for_every_player():
    scores, timing = _play_game(["random", "random", "random"])
    assert sorted(scores) == sorted(timing) == ["random (1)", "random (2)", "random (3)"]


def test_game_score_counts_wins_ties_and_losses():
    assert game_score({"a": 50, "b": 40}, "a") == 1.0
    assert game_score({"a": 50, "b": 40}, "b") == 0.0
    assert game_score({"a": 40, "b": 40}, "a") == 0.5
    assert game_score({"a": 40, "b": 40, "c": 30}, "c") == 0.0


def deal_after_setup(player_args: list[str], seed: int, reverse: bool = False):
    random.seed(seed)
    players = [make_player(arg, name) for arg, name in zip(player_args, unique_names(player_args))]
    if reverse:
        players.reverse()
    game = GameState()
    game.setup(players, [core], GoalBoardColor.GREEN)
    return (
        [bird.name for bird in game.bird_deck[:10]],
        [card.name for card in game.bonus_deck[:5]],
        [bird.name for bird in game.bird_tray],
        [goal.description() for goal in game.end_of_round_goals],
    )


def test_a_seed_deals_the_same_cards_whatever_the_seat_order():
    """The deal is what pairs two games. Play is not reproducible: options built from sets vary by process."""
    for seed in range(5):
        forward = deal_after_setup(["random", "random"], seed)
        assert forward == deal_after_setup(["random", "random"], seed, reverse=True)
        assert forward != deal_after_setup(["random", "random"], seed + 100)
