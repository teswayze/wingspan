from __future__ import annotations

import logging
import shutil
import typing as ty

from wingspan.bird import Bird
from wingspan.bonus import BonusCard
from wingspan.bots.fork_monte_carlo import Evaluation, ForkMonteCarloBot
from wingspan.player import Player
from wingspan.terminal import views

if ty.TYPE_CHECKING:
    from wingspan.game import GameState
    from wingspan.player import TypeWithName

_LOGGER = logging.getLogger(__name__)


class TerminalUser(Player):
    HELP = (
        "Available commands:\n"
        "\tcommon: Show the bird tray, birdfeeder, and end of round goals\n"
        "\tresource: See what resources all players have, including yourself\n"
        "\tboard: Look at your own board\n"
        "\tboard <player>: Look at another player's board\n"
        "\thand: Look at your bird cards and bonus cards\n"
        "\tdiscard: See the discard pile\n"
        "\tengine: Ask the engine (Monte Carlo rollouts) how each option scores. Takes a while\n"
        "\tprompt: Show the decision prompt and options again\n"
        "\thelp: Show this message"
    )

    def __init__(self, engine_rollouts: int = 100):
        self.view_handle = None
        self.engine_rollouts = engine_rollouts
        self._game: GameState | None = None
        self._engine: ForkMonteCarloBot | None = None
        self.width = shutil.get_terminal_size((views.DEFAULT_TERMINAL_WIDTH, 24)).columns

    def name(self) -> str:
        return "Player"

    def show_prompt_and_options(self, prompt: str, options: list[TypeWithName]) -> None:
        print(prompt)

        birds = []
        bonus_cards = []
        for i, opt in enumerate(options):
            print(f"{i + 1} {opt.name.replace('_', ' ')}")
            if isinstance(opt, Bird):
                birds.append(opt)
            if isinstance(opt, BonusCard):
                bonus_cards.append(opt)

        if len(birds) > 0:
            print(views.render_bird_cards(birds, self.width))
        if len(bonus_cards) > 0:
            print(views.render_bonus_cards(bonus_cards))

        print("\nEnter the number corresponding to your choice, or type 'help' for more options")

    def decide(self, prompt: str, options: list[TypeWithName]) -> TypeWithName:
        if self.view_handle is None:
            raise RuntimeError("TerminalUser must be attached to a game to make decisions")

        print()
        self.show_prompt_and_options(prompt, options)

        while True:
            response = input().strip()
            if response.lower() == "prompt":
                self.show_prompt_and_options(prompt, options)
                continue

            try:
                return options[int(response) - 1]
            except (ValueError, IndexError):
                pass

            if response.lower() == "engine":
                result = self._ask_engine(options, prompt)
                if result is not None:
                    return result  # we are inside a rollout, which carries on with this option
                continue

            if response and self._run_command(response):
                continue
            print("Invalid response! Enter the number corresponding to your choice, or type 'help' for more options")

    def _ask_engine(self, options: list[TypeWithName], prompt: str) -> TypeWithName | None:
        """Print what the engine makes of each option. Returns None in the usual case; in a rollout (a forked copy of
        the game) it returns the option under test, which has to be this decision's answer."""
        if len(options) < 2:
            print("There is nothing to decide between.")
            return None
        if self._game is None:
            print("The engine needs the game, and this player has not been attached to one.")
            return None
        try:
            if self._engine is None:
                self._engine = ForkMonteCarloBot("Engine", rollouts_per_option=self.engine_rollouts)
                self._engine.attach_game_state(self._game)
        except RuntimeError as error:  # no os.fork on this platform
            print(f"The engine is not available: {error}")
            return None

        print(f"Thinking ({self.engine_rollouts} rollouts for each of {len(options)} options)...", flush=True)
        result = self._engine.search(prompt, options, self)
        if not isinstance(result, Evaluation):
            return result
        names = [opt.name.replace("_", " ") for opt in options]
        print(views.render_engine_scores(names, result.means, result.win_rates, self.engine_rollouts, result.best))
        return None

    def _run_command(self, response: str) -> bool:
        """Run a command that views the game state. Returns False if `response` is not a command."""
        command, _, argument = response.partition(" ")
        command = command.lower()
        if command not in ("help", "common", "resource", "resources", "board", "hand", "discard"):
            return False

        if command == "help":
            print(self.HELP)
            return True

        assert self.view_handle is not None

        view = self.view_handle(self)
        if command == "common":
            print(views.render_common(view, self.width))
        elif command in ("resource", "resources"):
            print(views.render_resources(view))
        elif command == "hand":
            print(views.render_hand(view, self.width))
        elif command == "discard":
            print(views.render_discard(view))
        else:
            # command == "board"
            found = views.find_player_board(view, argument)
            print(found if isinstance(found, str) else views.render_board(found[0], found[1], self.width))
        return True

    def attach_game_state(self, game_state: GameState):
        self._game = game_state

    def receive_whisper(self, message):
        _LOGGER.info(message)

    def set_game_view_handle(self, view_handle):
        self.view_handle = view_handle
