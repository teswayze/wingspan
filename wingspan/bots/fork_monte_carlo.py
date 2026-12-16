"""A bot that picks the option whose random playouts score best, using os.fork() to run the playouts.

At a decision the process holds the entire game, including every pending frame of the engine's call stack. For each
candidate option the bot forks a child. The child answers `decide` with that option, so `decide` returns and the game
carries on inside the child, with every player (including this one) choosing at random from then on. At the end of
the game the child reports its score margin through a pipe and exits. The parent never replays or reconstructs
anything, so every decision anywhere in the engine can be searched.

Only works where os.fork exists (Linux and macOS).

A child resumes the code that called `decide`, and carries on until the game ends. So the game must be played to the
end by the caller's own code (`game.play_game()`), which is also true during `game.setup(...)` if the bot searches
there: the caller has to go on to call play_game. A child that somehow escapes is killed by a timeout.
"""

from __future__ import annotations

import gc
import logging
import os
import random
import signal
import struct
import sys
import time
import traceback
import typing as ty

from wingspan.bots.value_bot import ValueBot
from wingspan.player import Player

if ty.TYPE_CHECKING:
    from wingspan.game import GameState
    from wingspan.player import TypeWithName

_RESULT = struct.Struct("d")


def _ignore_whisper(message: str):
    pass


def determinize(game: GameState, me: Player):
    """Shuffle the information `me` cannot see: the draw pile with the opponents' hands, and the bonus deck with the
    opponents' bonus cards. Sizes are unchanged. Lists are changed in place because pending engine frames may hold them.

    This ignores what `me` has legitimately learned about opponents' hands, such as cards they took from the tray.
    """
    opponents = [ps for ps in game.player_states if ps.player is not me]
    _shuffle_hidden(game.bird_deck, [ps.birds_in_hand for ps in opponents])
    _shuffle_hidden(game.bonus_deck, [ps.bonus_cards for ps in opponents])


def _shuffle_hidden[T](deck: list[T], hands: list[list[T]]):
    sizes = [len(hand) for hand in hands]
    pool = deck + [card for hand in hands for card in hand]
    random.shuffle(pool)
    start = 0
    for hand, size in zip(hands, sizes):
        hand[:] = pool[start : start + size]
        start += size
    deck[:] = pool[start:]


class ForkMonteCarloBot(Player):
    """Flat Monte Carlo: scores every option by its average final score margin over random playouts.

    The margin is this player's final score minus the best opponent's. Options are tried the same number of times.
    """

    def __init__(
        self,
        name: str = "MonteCarlo",
        rollouts_per_option: int = 30,
        max_parallel: int | None = None,
        rollout_timeout_seconds: int = 60,
        rollout_player: ty.Callable[[], Player] | None = None,
    ):
        if not hasattr(os, "fork"):
            raise RuntimeError("ForkMonteCarloBot needs os.fork, which this platform does not have")
        self._name = name
        self.rollouts_per_option = rollouts_per_option
        self.max_parallel = max_parallel or os.cpu_count() or 1
        self.rollout_timeout_seconds = rollout_timeout_seconds
        # Makes the player that stands in for each seat (this one's included) inside a rollout; ValueBot unless told
        self.rollout_player = rollout_player if rollout_player is not None else ValueBot
        self.determinize = True
        self._game: GameState | None = None
        self._report_fd: int | None = None  # set only in a forked child
        self._option_index: int | None = None  # likewise: which option this rollout is testing

        # The margins from the latest decision, one list per option; for tests and for curious humans
        self.last_margins: list[list[float]] = []

        self._total_time = 0.0

    def name(self) -> str:
        return self._name

    def total_time(self):
        return self._total_time

    def attach_game_state(self, game_state: GameState):
        self._game = game_state

    def decide(self, prompt: str, options: list[TypeWithName]) -> TypeWithName:
        start = time.perf_counter()

        assert self._game is not None, "ForkMonteCarloBot must be attached to a game to make decisions"
        assert len(options) >= 2, f"Only {len(options)} options"

        margins: list[list[float]] = [[] for _ in options]
        waiting = [i for i in range(len(options)) for _ in range(self.rollouts_per_option)]
        running: list[tuple[int, int, int]] = []  # (option index, pid, read fd)

        try:
            while waiting or running:
                while waiting and len(running) < self.max_parallel:
                    i = waiting.pop()
                    child = self._fork_rollout()
                    if child is None:
                        # We are the child: answer with the option under test and play on
                        self._option_index = i
                        return options[i]
                    running.append((i, *child))
                i, pid, read_fd = running.pop(0)
                margins[i].append(self._collect(pid, read_fd, prompt))
        except BaseException:
            # A rollout failed. Don't leave the others behind. (Not a `finally`: a child returns through here too, and
            # its `running` list holds its siblings.)
            for _, pid, read_fd in running:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
                os.close(read_fd)
            raise

        self.last_margins = margins
        means = [sum(m) / len(m) for m in margins]
        choice = options[means.index(max(means))]

        self._total_time += time.perf_counter() - start
        return choice

    def _fork_rollout(self) -> tuple[int, int] | None:
        """Returns None in the child, and (pid, read fd) in the parent."""
        sys.stdout.flush()
        sys.stderr.flush()
        read_fd, write_fd = os.pipe()
        pid = os.fork()
        if pid != 0:
            os.close(write_fd)
            return pid, read_fd

        # Child. Nothing from here may escape into the parent's frames, which this process also holds.
        try:
            os.close(read_fd)
            self._report_fd = write_fd
            signal.alarm(self.rollout_timeout_seconds)  # a child that escapes into the caller's code must not live on
            random.seed()  # forked children share the parent's RNG state, so without this every rollout is identical
            logging.disable(logging.CRITICAL)
            gc.freeze()  # the inherited heap is shared with the parent; don't let this child's GC touch (and copy) it
            assert self._game is not None
            for player_state in self._game.player_states:
                self._stand_in(self._game, player_state.player)
            if self.determinize:
                determinize(self._game, self)
            return None
        except BaseException:  # noqa: BLE001 - whatever goes wrong, this child must not run the parent's code
            traceback.print_exc()
            os._exit(1)

    def _stand_in(self, game: GameState, seat: Player):
        """Make `seat` play by a fresh rollout player. The seat's own object stays in the game (pending engine frames
        hold it, and so does the child's game_over report), so only its decide and receive_whisper are swapped."""
        stand_in = self.rollout_player()
        stand_in.set_game_view_handle(lambda _: game.view_from_perspective(seat))
        stand_in.attach_game_state(game)
        seat.decide = stand_in.decide  # type: ignore[method-assign]
        seat.receive_whisper = _ignore_whisper  # type: ignore[method-assign]

    def _collect(self, pid: int, read_fd: int, prompt: str) -> float:
        data = b""
        while len(data) < _RESULT.size:
            chunk = os.read(read_fd, _RESULT.size - len(data))
            if not chunk:
                break
            data += chunk
        os.close(read_fd)
        _, status = os.waitpid(pid, 0)
        if len(data) < _RESULT.size:
            raise RuntimeError(f"A rollout crashed while evaluating {prompt!r} (exit status {status}); see stderr")
        return _RESULT.unpack(data)[0]

    def game_over(self, final_scores: list[tuple[Player, int]]):
        if self._report_fd is None:
            return
        mine = next(score for player, score in final_scores if player is self)
        best_other = max(score for player, score in final_scores if player is not self)
        os.write(self._report_fd, _RESULT.pack(mine - best_other))
        os._exit(0)  # never return into the parent's code

    def game_aborted(self, error: BaseException):
        if self._report_fd is None:
            return
        traceback.print_exception(error)
        os._exit(1)
