"""The engine hooks for simulation bots, and the fork-based Monte Carlo bot."""

import os
import random
import typing as ty

import pytest
from support import ScriptedPlayer, hand, make_bird, make_game

from wingspan.bots import fork_monte_carlo
from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot, determinize
from wingspan.bots.random_bot import RandomBot
from wingspan.bots.value_bot import ValueBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import Player

needs_fork = pytest.mark.skipif(not hasattr(os, "fork"), reason="needs os.fork")


def start_game(*players: Player, seed: int = 1) -> GameState:
    """A set up game with `players` seated. Setup is done by random bots, so a searching bot never forks during it
    (a child resumes the caller's code, so searching is only safe where the caller goes on to play_game)."""
    random.seed(seed)
    game = GameState()
    game.setup([RandomBot(f"Random-{i}") for i in range(len(players))], [core], GoalBoardColor.GREEN)
    seats = {id(ps): ps for ps in game.player_states}
    for player_state, player in zip(list(seats.values()), players):
        player_state.player = player
        player.set_game_view_handle(game.view_from_perspective)
        player.attach_game_state(game)
    return game


def assert_no_children_left():
    with pytest.raises(ChildProcessError):
        os.waitpid(-1, os.WNOHANG)


# ---------------------------------------------------------------------------
# Hooks on Player
# ---------------------------------------------------------------------------


class Recorder(RandomBot):
    def __init__(self, name: str = "Recorder"):
        super().__init__(name)
        self.game = None
        self.final_scores = None
        self.aborted_with = None

    def attach_game_state(self, game_state):
        self.game = game_state

    def game_over(self, final_scores):
        self.final_scores = final_scores

    def game_aborted(self, error):
        self.aborted_with = error


def test_players_get_the_real_game_state_at_setup():
    a, b = Recorder("a"), Recorder("b")
    random.seed(1)
    game = GameState()
    game.setup([a, b], [core], GoalBoardColor.GREEN)
    assert a.game is game and b.game is game


def test_game_over_gives_every_player_every_final_score():
    a, b = Recorder("a"), Recorder("b")
    random.seed(1)
    game = GameState()
    game.setup([a, b], [core], GoalBoardColor.GREEN)
    game.play_game()
    expected = [(ps.player, ps.end_of_game_score()) for ps in game.player_states]
    assert a.final_scores == expected and b.final_scores == expected
    assert a.aborted_with is None


def test_game_aborted_is_called_and_the_error_still_propagates():
    a = Recorder()
    boom = ScriptedPlayer(name="boom")  # an empty script fails on its first decision
    game = start_game(a, boom)
    with pytest.raises(AssertionError):
        game.play_game()
    assert isinstance(a.aborted_with, AssertionError)
    assert a.final_scores is None


def test_default_hooks_do_nothing():
    game = start_game(ScriptedPlayer(name="A"), ScriptedPlayer(name="B"))
    player = game.player_states[0].player
    player.attach_game_state(game)
    player.game_over([])
    player.game_aborted(RuntimeError())


# ---------------------------------------------------------------------------
# Determinization
# ---------------------------------------------------------------------------


def test_determinization_keeps_my_cards_and_every_size_and_shuffles_hidden_ones():
    me, other = ScriptedPlayer(name="me"), ScriptedPlayer(name="other")
    game, [mine, theirs] = make_game(me, other, deck_size=30)
    hand(mine, *[make_bird(f"MINE-{i}") for i in range(3)])
    hand(theirs, *[make_bird(f"THEIRS-{i}") for i in range(4)])
    game.bonus_deck = [make_bonus(f"DECK-{i}") for i in range(5)]
    theirs.bonus_cards = [make_bonus("THEIR-BONUS")]
    mine.bonus_cards = [make_bonus("MY-BONUS")]

    my_hand_before = list(mine.birds_in_hand)
    everything_before = sorted(b.name for b in game.bird_deck + theirs.birds_in_hand)
    hand_list, deck_list = theirs.birds_in_hand, game.bird_deck
    bonus_before = sorted(c.name for c in game.bonus_deck + theirs.bonus_cards)

    changed = False
    for seed in range(20):
        random.seed(seed)
        determinize(game, me)
        changed |= [b.name for b in theirs.birds_in_hand] != [f"THEIRS-{i}" for i in range(4)]
        assert mine.birds_in_hand == my_hand_before
        assert [c.name for c in mine.bonus_cards] == ["MY-BONUS"]
        assert len(theirs.birds_in_hand) == 4 and len(theirs.bonus_cards) == 1 and len(game.bonus_deck) == 5
        assert sorted(b.name for b in game.bird_deck + theirs.birds_in_hand) == everything_before
        assert sorted(c.name for c in game.bonus_deck + theirs.bonus_cards) == bonus_before
    assert changed
    # Pending engine frames may hold these lists, so they must be changed in place
    assert theirs.birds_in_hand is hand_list and game.bird_deck is deck_list


def make_bonus(name):
    from support import FakeBonus

    return FakeBonus(name)


# ---------------------------------------------------------------------------
# The bot
# ---------------------------------------------------------------------------


class RecordingBot(ForkMonteCarloBot):
    """Remembers every decision it made in the real game (the parent). Children run the same code but are discarded."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.history: list[tuple[str, int, list[list[float]]]] = []

    def decide(self, prompt, options):
        choice = super().decide(prompt, options)
        if self._report_fd is None:
            self.history.append((prompt, options.index(choice), self.last_margins))
        return choice


class RiggedBot(RecordingBot):
    """Reports a margin that depends only on the index of the option the child was told to play."""

    MARGINS: ty.ClassVar[list[float]] = [-5.0, 9.0, 2.0, 0.0, -1.0, 3.0, 1.0, -2.0, 4.0, 0.5, -3.0]

    def game_over(self, final_scores):
        if self._report_fd is not None:
            assert self._option_index is not None
            os.write(self._report_fd, fork_monte_carlo._RESULT.pack(self.MARGINS[self._option_index]))
            os._exit(0)


@needs_fork
def test_the_bot_picks_the_option_with_the_best_average_margin():
    bot = RiggedBot(rollouts_per_option=2)
    start_game(bot, RandomBot(), seed=5).play_game()
    assert bot.history
    for prompt, chosen, margins in bot.history:
        assert chosen == 1, prompt  # index 1 is rigged to be the best
        assert margins == [[RiggedBot.MARGINS[i]] * 2 for i in range(len(margins))]
    assert_no_children_left()


@needs_fork
def test_a_crash_in_a_rollout_is_reported_not_swallowed(capfd):
    class Exploding(RandomBot):
        def decide(self, prompt, options):
            raise ValueError("rollout bug")

    bot = ForkMonteCarloBot(rollouts_per_option=2, rollout_player=Exploding)
    game = start_game(bot, RandomBot(), seed=6)
    with pytest.raises(RuntimeError, match="rollout crashed"):
        game.play_game()
    assert "rollout bug" in capfd.readouterr().err
    assert_no_children_left()  # the other rollouts of that decision were cleaned up too


@needs_fork
def test_a_crash_while_setting_up_a_child_is_reported(monkeypatch):
    bot = ForkMonteCarloBot(rollouts_per_option=2)
    game = start_game(bot, RandomBot(), seed=7)

    def explode(game, me):
        raise ValueError("bad determinization")

    monkeypatch.setattr(fork_monte_carlo, "determinize", explode)
    with pytest.raises(RuntimeError, match="rollout crashed"):
        game.play_game()
    assert_no_children_left()


def test_the_bot_needs_a_game_and_at_least_two_options():
    bot = ForkMonteCarloBot()
    with pytest.raises(AssertionError):
        bot.decide("Pick", [])


def test_the_bot_refuses_to_run_without_fork(monkeypatch):
    monkeypatch.delattr(os, "fork")
    with pytest.raises(RuntimeError, match="os.fork"):
        ForkMonteCarloBot()


@needs_fork
def test_the_bot_can_also_search_during_setup_when_the_caller_goes_on_to_play_the_game():
    random.seed(8)
    bot = ForkMonteCarloBot(rollouts_per_option=1)
    game = GameState()
    game.setup([bot, RandomBot()], [core], GoalBoardColor.GREEN)
    game.play_game()  # each child resumes here, plays the game out and exits from game_over
    assert all(ps.end_of_game_score() > 0 for ps in game.player_states)
    assert_no_children_left()


class StandIn(RandomBot):
    """A rollout player that remembers whose seat it was given and what it was asked (visible only inside a child)"""

    made: ty.ClassVar[list["StandIn"]] = []

    def __init__(self):
        super().__init__("StandIn")
        self.asked = 0
        self.attached = None
        self.view_handle: ty.Callable | None = None
        StandIn.made.append(self)

    def set_game_view_handle(self, view_handle):
        self.view_handle = view_handle

    def attach_game_state(self, game_state):
        self.attached = game_state

    def decide(self, prompt, options):
        self.asked += 1
        assert self.view_handle is not None
        own_seat = self.view_handle(self).own_player_state.player
        assert own_seat is not self  # the view is the seat's, not this stand-in's
        return super().decide(prompt, options)


class StandInReportingBot(ForkMonteCarloBot):
    """Reports, from inside the rollout, how many seats had a stand-in that was asked something"""

    def game_over(self, final_scores):
        if self._report_fd is not None:
            asked = sum(1 for stand_in in StandIn.made if stand_in.asked and stand_in.attached is self._game)
            os.write(self._report_fd, fork_monte_carlo._RESULT.pack(float(asked)))
            os._exit(0)


@needs_fork
def test_every_seat_in_a_rollout_is_played_by_its_own_stand_in():
    class Reporter(StandInReportingBot):
        seen: ty.ClassVar[list[float]] = []

        def decide(self, prompt, options):
            choice = super().decide(prompt, options)
            if self._report_fd is None:
                Reporter.seen.extend(m for ms in self.last_margins for m in ms)
            return choice

    Reporter.seen.clear()
    bot = Reporter(rollouts_per_option=1, rollout_player=StandIn)
    start_game(bot, RandomBot("Other"), seed=3).play_game()
    assert 2.0 in Reporter.seen  # in some rollout both seats, the opponent's as well as the bot's, were stand-in played
    assert set(Reporter.seen) <= {0.0, 1.0, 2.0}
    assert_no_children_left()


@needs_fork
def test_the_real_players_stay_seated_and_stand_ins_play_for_them():
    game = start_game(RandomBot("A"), RandomBot("B"), seed=2)
    seats = [ps.player for ps in game.player_states]
    bot = ForkMonteCarloBot(rollout_player=lambda: RandomBot("Stand-in"))
    bot._game = game
    bot._stand_in(game, seats[0])
    assert [ps.player for ps in game.player_states] == seats
    assert seats[0].decide.__self__ is not seats[0]  # type: ignore[attr-defined]


def test_the_default_rollout_player_is_the_value_bot():
    assert ForkMonteCarloBot().rollout_player is ValueBot
