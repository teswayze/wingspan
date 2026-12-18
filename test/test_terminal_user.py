"""The terminal player's `engine` command, which asks a ForkMonteCarloBot what it would do."""

import builtins
import itertools
import os
import re

import pytest
from test_fork_bot import assert_no_children_left, needs_fork, start_game

from wingspan.bots.random_bot import RandomBot
from wingspan.terminal.user import TerminalUser


def type_keys(monkeypatch, *first):
    """Feed these lines to `input`, then answer '1' for ever. Returns how many lines have been read."""
    lines = itertools.chain(first, itertools.repeat("1"))
    read = []
    monkeypatch.setattr(builtins, "input", lambda *_: read.append(next(lines)) or read[-1])
    return read


@needs_fork
def test_the_engine_command_scores_every_option_and_the_game_goes_on(monkeypatch, capsys):
    read = type_keys(monkeypatch, "engine", "help", "engine")
    user = TerminalUser(engine_rollouts=4)
    game = start_game(user, RandomBot("Other"), seed=5)
    user.attach_game_state(game)
    user.set_game_view_handle(game.view_from_perspective)

    scores = game.play_game()

    output = capsys.readouterr().out
    assert set(scores) == {"Player", "Other"}
    assert read[:3] == ["engine", "help", "engine"]
    assert output.count("Engine (4 rollouts per option)") == 2  # no rollout printed anything, or asked for input
    assert output.count("The engine would choose") == 2
    assert re.search(r"Thinking \(4 rollouts for each of \d options\)", output)
    assert "engine: Ask the engine" in output  # in the help text
    assert_no_children_left()


@needs_fork
def test_the_engine_reports_a_margin_and_win_rate_for_each_option(monkeypatch, capsys):
    type_keys(monkeypatch, "engine")
    user = TerminalUser(engine_rollouts=3)
    game = start_game(user, RandomBot("Other"), seed=2)
    user.attach_game_state(game)
    user.set_game_view_handle(game.view_from_perspective)
    game.play_game()
    lines = [line for line in capsys.readouterr().out.splitlines() if line[2:4] in ("1 ", "2 ", "3 ", "4 ")]
    options = [line for line in lines if "%" in line]
    assert len(options) >= 2
    assert sum(line.startswith("*") for line in options) == 1
    for line in options:
        _, _, rest = line.partition(": ")
        margin, share = rest.split(", ")
        float(margin)
        assert share.endswith("%")


def test_the_engine_has_nothing_to_say_about_a_forced_move(monkeypatch, capsys):
    type_keys(monkeypatch, "engine", "1")
    user = TerminalUser()
    user.set_game_view_handle(lambda _: None)
    assert user.decide("Exit game", [pytest.importorskip("wingspan.player").BinaryAnswer.YES]).name == "YES"
    assert "nothing to decide between" in capsys.readouterr().out


def test_the_engine_needs_a_game(monkeypatch, capsys):
    from wingspan.player import BinaryAnswer

    type_keys(monkeypatch, "engine", "1")
    user = TerminalUser()
    user.set_game_view_handle(lambda _: None)
    user.decide("Question?", [BinaryAnswer.YES, BinaryAnswer.NO])
    assert "not been attached to one" in capsys.readouterr().out


@needs_fork
def test_the_engine_stops_cleanly_when_interrupted(monkeypatch):
    """Ctrl-C while the engine thinks must not leave rollouts running"""
    type_keys(monkeypatch, "engine")
    user = TerminalUser(engine_rollouts=50)
    game = start_game(user, RandomBot("Other"), seed=3)
    user.attach_game_state(game)
    user.set_game_view_handle(game.view_from_perspective)

    def interrupted(fd, count):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, "read", interrupted)
    with pytest.raises(KeyboardInterrupt):
        game.play_game()
    monkeypatch.undo()
    assert_no_children_left()
