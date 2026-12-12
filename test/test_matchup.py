import random

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.bots.matchup import _play_game, by_value, game_score, make_player, unique_names
from wingspan.bots.random_bot import RandomBot


def test_unique_names_only_touches_repeats():
    assert unique_names(["random", "monte-carlo-5"]) == ["random", "monte-carlo-5"]
    assert unique_names(["random", "random", "monte-carlo-5"]) == ["random (1)", "random (2)", "monte-carlo-5"]


def test_make_player_parses_the_rollout_count():
    assert isinstance(make_player("random", "r"), RandomBot)
    bot = make_player("monte-carlo-7", "m")
    assert isinstance(bot, ForkMonteCarloBot) and bot.rollouts_per_option == 7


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


def test_the_same_seed_replays_the_same_game():
    scores = _play_game(["random", "random"], seed=5)[0]  # [1] is wall-clock timing, which varies
    assert scores == _play_game(["random", "random"], seed=5)[0]
    assert scores != _play_game(["random", "random"], seed=6)[0]


def test_reversing_the_seats_of_identical_bots_mirrors_the_game():
    """The same seed deals the same cards to the same seats, so identical bots swap results exactly"""
    for seed in range(5):
        forward, _ = _play_game(["random", "random"], seed=seed)
        backward, _ = _play_game(["random", "random"], seed=seed, reverse=True)
        assert forward["random (1)"] == backward["random (2)"]
        assert forward["random (2)"] == backward["random (1)"]


def test_seeding_does_not_leave_the_global_rng_in_a_surprising_place():
    random.seed(1)
    expected = random.random()
    random.seed(1)
    _play_game(["random", "random"], seed=99)
    assert random.random() != expected  # it was reseeded by the game; callers must not rely on their own seed
