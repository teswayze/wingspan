import pytest

from wingspan.bots.random_bot import RandomBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor

NUM_GAMES = 1000


class RandomBotExtraChecks(RandomBot):
    def decide(self, prompt, options):
        assert len(options) >= 2, f"Only {len(options)} options"

        for option in options:
            assert hasattr(option, "name") and isinstance(option.name, str), f"Bad type in {options}"

        return super().decide(prompt, options)


@pytest.mark.parametrize("num_players", [2, 3, 4, 5])
def test_game_doesnt_crash_on_random_behavior(num_players: int):
    for _ in range(NUM_GAMES):
        game = GameState()
        game.setup(
            players=[RandomBotExtraChecks(f"Random-{i}") for i in range(num_players)],
            expansion_sets=[core],
            goal_board_color=GoalBoardColor.GREEN,
        )
        game.play_game()
