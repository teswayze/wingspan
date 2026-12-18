import logging

from wingspan.bots.fork_monte_carlo import ForkMonteCarloBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import BinaryAnswer
from wingspan.terminal.user import TerminalUser

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    game = GameState()
    user = TerminalUser()
    game.setup([user, ForkMonteCarloBot(rollouts_per_option=100)], [core], GoalBoardColor.GREEN)
    game.play_game()

    # So we can look at the boards after the game is over
    user.decide("Exit game", [BinaryAnswer.YES])
