from __future__ import annotations

import logging
import shutil

from wingspan.player import Player
from wingspan.terminal import views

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

    def name(self) -> str:
        return "Player"

    def show_prompt_and_options(self, prompt: str, options: list[str]) -> str:
        print(prompt)
        for i, opt in enumerate(options):
            print(f'{i+1} {opt}')
        print("\nEnter the number corresponding to your choice, or type 'help' for more options")

    def decide(self, prompt: str, options: list[str]) -> str:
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

        if self.view_handle is None:
            print("There is no game in progress to look at.")
            return True

        view = self.view_handle(self)
        width = shutil.get_terminal_size((views.DEFAULT_TERMINAL_WIDTH, 24)).columns
        if command == "common":
            print(views.render_common(view, width))
        elif command in ("resource", "resources"):
            print(views.render_resources(view))
        elif command == "hand":
            print(views.render_hand(view, width))
        elif command == "discard":
            print(views.render_discard(view))
        else:
            found = views.find_player_board(view, argument)
            print(found if isinstance(found, str) else views.render_board(found[0], found[1], width))
        return True

    def receive_whisper(self, message):
        _LOGGER.info(message)

    def set_game_view_handle(self, view_handle):
        self.view_handle = view_handle
