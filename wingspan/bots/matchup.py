import multiprocessing
import os
import sys
from collections import defaultdict

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.bots.random_bot import RandomBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import Player

NUM_GAMES = 100


def make_player(arg: str) -> Player:
    if arg.lower().startswith("random"):
        return RandomBot(name=arg)
    if arg.lower().startswith("monte-carlo-"):
        return ForkMonteCarloBot(
            name=arg,
            rollouts_per_option=int(arg.lower().removeprefix("monte-carlo-")),
        )
    raise ValueError(arg)


def _play_game(player_args: list[str]) -> tuple[dict[str, int], dict[str, float]]:
    players = [make_player(p) for p in player_args]
    game = GameState()
    game.setup(players, [core], GoalBoardColor.GREEN)
    scores = game.play_game()

    timing = {p.name(): p.total_time() for p in players}
    return scores, timing


if __name__ == "__main__":
    player_args = sys.argv[1:]
    assert 2 <= len(player_args) <= 5, "Must have between 2 and 5 players"

    pool = multiprocessing.Pool(processes=os.cpu_count(), maxtasksperchild=1)
    results = pool.map(_play_game, [player_args] * NUM_GAMES)

    total_scores = defaultdict(lambda: 0)
    total_wins = defaultdict(lambda: 0)
    total_time = defaultdict(lambda: 0.0)
    for scores, timing in results:
        for p, score in scores.items():
            total_scores[p] += score
            if score == max(scores.values()):
                total_wins[p] += 1
        for p, time_ in timing.items():
            total_time[p] += time_

    average_scores = {p: score / NUM_GAMES for p, score in sorted(total_scores.items(), reverse=True)}
    winrates = {p: wins / NUM_GAMES for p, wins in sorted(total_wins.items(), reverse=True)}
    time_per_game = {p: time / 100 for p, time in sorted(total_time.items())}

    print(f"After 100 games:\n{average_scores = }\n{winrates = }\n{time_per_game = }")
