from __future__ import annotations

import logging
import shutil
import typing as ty

from wingspan.bird import Bird
from wingspan.bonus import BonusCard
from wingspan.player import Player
from wingspan.terminal import views

if ty.TYPE_CHECKING:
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
        "\tprompt: Show the decision prompt and options again\n"
        "\thelp: Show this message"
    )

    def __init__(self):
        self.view_handle = None
        self.width = shutil.get_terminal_size((views.DEFAULT_TERMINAL_WIDTH, 24)).columns

    def name(self) -> str:
        return "Player"

    def show_prompt_and_options(self, prompt: str, options: list[TypeWithName]) -> TypeWithName:
        print(prompt)

        birds = []
        bonus_cards = []
        for i, opt in enumerate(options):
            print(f'{i+1} {opt.name.replace('_', ' ')}')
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

            if response and self._run_command(response):
                continue
            print("Invalid response! Enter the number corresponding to your choice, or type 'help' for more options")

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

    def receive_whisper(self, message):
        _LOGGER.info(message)

    def set_game_view_handle(self, view_handle):
        self.view_handle = view_handle
