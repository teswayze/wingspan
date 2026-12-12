import logging

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.terminal.user import TerminalUser

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    game = GameState()
    game.setup([TerminalUser(), ForkMonteCarloBot(rollouts_per_option=100)], [core], GoalBoardColor.GREEN)
    game.play_game()
