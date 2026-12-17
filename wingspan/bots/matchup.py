"""Play bots against each other.

    python -m wingspan.bots.matchup monte-carlo-30 random

With two players this runs an SPRT (see sprt.py) of whether the first bot wins more than the second. Games come in
pairs: both play the same seed (same decks, goals, tray and opening hands), once in each order, and the pair's score
is the first bot's share of the two games, with ties counting half. It stops when the test is decided or after
`--max-pairs` pairs. With three to five players it plays `--games` games and reports averages.
"""

import argparse
import multiprocessing
import os
import random
import sys
from collections import Counter, defaultdict

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.bots.random_bot import RandomBot
from wingspan.bots.sprt import Sprt, Verdict
from wingspan.bots.value_bot import ValueBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import Player

NUM_GAMES = 100
MAX_PAIRS = 5000

Result = tuple[dict[str, int], dict[str, float]]  # scores by player name, seconds spent deciding by player name


def make_player(arg: str, name: str) -> Player:
    if arg.lower().startswith("random"):
        return RandomBot(name=name)
    if arg.lower() == "value":
        return ValueBot(name=name)
    if arg.lower() == "value-no-abilities":
        return ValueBot(name=name, use_abilities=False)
    if arg.lower().startswith("monte-carlo-random-"):
        return ForkMonteCarloBot(
            name=name,
            rollouts_per_option=int(arg.lower().removeprefix("monte-carlo-random-")),
            rollout_player=RandomBot,
        )
    if arg.lower().startswith("monte-carlo-"):
        return ForkMonteCarloBot(
            name=name,
            rollouts_per_option=int(arg.lower().removeprefix("monte-carlo-")),
        )
    raise ValueError(arg)


def unique_names(player_args: list[str]) -> list[str]:
    """The arguments themselves, with " (2)", " (3)"... added to repeats so that scores can be reported by name"""
    seen: Counter[str] = Counter()
    names = []
    for arg in player_args:
        seen[arg] += 1
        names.append(arg if player_args.count(arg) == 1 else f"{arg} ({seen[arg]})")
    return names


def _play_game(player_args: list[str], seed: int | None = None, reverse: bool = False) -> Result:
    """Play one game. With a seed the deal (decks, goals, tray) is the same every time, but play is not: some options
    are built from sets, whose order varies by process. `reverse` seats the players in the opposite order."""
    if seed is not None:
        random.seed(seed)
    players = [make_player(arg, name) for arg, name in zip(player_args, unique_names(player_args))]
    if reverse:
        players.reverse()
    game = GameState()
    game.setup(players, [core], GoalBoardColor.GREEN)
    scores = game.play_game()

    timing = {p.name(): p.total_time() for p in players}
    return scores, timing


def _play_task(task: tuple[list[str], int | None, bool]) -> Result:
    return _play_game(*task)


def by_value(totals: dict[str, float]) -> dict[str, float]:
    return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))


def game_score(scores: dict[str, int], name: str) -> float:
    """1 for a win, 0.5 for a tie (including a tie for first), 0 for a loss"""
    best = max(scores.values())
    if scores[name] < best:
        return 0.0
    return 1.0 if list(scores.values()).count(best) == 1 else 0.5


def summarize(results: list[Result]) -> str:
    total_scores: defaultdict[str, int] = defaultdict(int)
    total_wins: defaultdict[str, int] = defaultdict(int)
    total_time: defaultdict[str, float] = defaultdict(float)
    for scores, timing in results:
        for p, score in scores.items():
            total_scores[p] += score
            if score == max(scores.values()):
                total_wins[p] += 1
        for p, time_ in timing.items():
            total_time[p] += time_

    n = len(results)
    average_scores = by_value({p: score / n for p, score in total_scores.items()})
    winrates = by_value({p: wins / n for p, wins in total_wins.items()})
    time_per_game = {p: time / n for p, time in sorted(total_time.items())}
    return f"After {n} games:\n{average_scores = }\n{winrates = }\n{time_per_game = }"


def run_fixed(player_args: list[str], num_games: int) -> str:
    """A fixed number of unseeded games, each in a fresh process"""
    with multiprocessing.Pool(processes=os.cpu_count(), maxtasksperchild=1) as pool:
        results = list(pool.imap_unordered(_play_task, [(player_args, None, False)] * num_games, chunksize=1))
    return summarize(results)


def run_sprt(player_args: list[str], sprt: Sprt, max_pairs: int, first_seed: int = 0) -> tuple[Sprt, list[Result]]:
    """Test whether player_args[0] beats player_args[1], two games per seed.

    Results are consumed in the order the games were scheduled, not the order they finish, because stopping on whichever
    games happen to finish first (the quick ones) would bias a sequential test.
    """
    first = unique_names(player_args)[0]
    tasks = [(player_args, first_seed + pair, reverse) for pair in range(max_pairs) for reverse in (False, True)]
    results: list[Result] = []
    # A fresh process for every game (chunksize=1 with maxtasksperchild=1) so nothing accumulates across games
    with multiprocessing.Pool(processes=os.cpu_count(), maxtasksperchild=1) as pool:
        for result in pool.imap(_play_task, tasks, chunksize=1):
            results.append(result)
            if len(results) % 2 == 0:
                pair = results[-2:]
                sprt.add(sum(game_score(scores, first) for scores, _ in pair) / 2)
                if sprt.n % 10 == 0 or sprt.verdict != Verdict.CONTINUE:
                    print(
                        f"{sprt.n} pairs: mean score {sprt.mean:.3f}, LLR {sprt.llr:+.2f} "
                        f"(stop outside {sprt.lower_bound:+.2f}..{sprt.upper_bound:+.2f})",
                        file=sys.stderr,
                        flush=True,
                    )
                if sprt.verdict != Verdict.CONTINUE:
                    break
        # Leaving the `with` terminates the pool, abandoning games still in flight
    return sprt, results


def sprt_report(player_args: list[str], sprt: Sprt, results: list[Result]) -> str:
    first, second = unique_names(player_args)
    outcomes = Counter(game_score(scores, first) for scores, _ in results)
    verdict = sprt.verdict if sprt.verdict != Verdict.CONTINUE else "inconclusive: ran out of games"
    verdict = verdict.value if isinstance(verdict, Verdict) else verdict
    return (
        f"{first} vs {second}: {verdict}\n"
        f"{sprt.n} pairs ({len(results)} games); {first} won {outcomes[1.0]}, tied {outcomes[0.5]}, "
        f"lost {outcomes[0.0]}; mean pair score {sprt.mean:.3f}; LLR {sprt.llr:+.2f}\n"
        f"H0: mean score {sprt.p0}, H1: {sprt.p1}; alpha {sprt.alpha}, beta {sprt.beta}\n" + summarize(results)
    )


def main(argv: list[str]):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "players",
        nargs="+",
        help="random | value | value-no-abilities | monte-carlo-<rollouts per option> (value-guided rollouts) | monte-carlo-random-<n>",
    )
    parser.add_argument("--games", type=int, default=NUM_GAMES, help="games to play with 3-5 players")
    parser.add_argument("--max-pairs", type=int, default=MAX_PAIRS, help="give up after this many seed pairs")
    parser.add_argument("--p0", type=float, default=0.50, help="H0: the first bot's mean score")
    parser.add_argument("--p1", type=float, default=0.51, help="H1: the first bot's mean score")
    parser.add_argument("--alpha", type=float, default=0.05)
    parser.add_argument("--beta", type=float, default=0.05)
    parser.add_argument("--seed", type=int, default=0, help="seed of the first pair; later pairs count up from it")
    args = parser.parse_args(argv)

    if not 2 <= len(args.players) <= 5:
        parser.error("Must have between 2 and 5 players")
    if len(args.players) > 2:
        print(run_fixed(args.players, args.games))
        return
    sprt = Sprt(p0=args.p0, p1=args.p1, alpha=args.alpha, beta=args.beta)
    sprt, results = run_sprt(args.players, sprt, args.max_pairs, args.seed)
    print(sprt_report(args.players, sprt, results))


if __name__ == "__main__":
    main(sys.argv[1:])
