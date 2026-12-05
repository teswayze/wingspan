import logging

from wingspan.bots.random import RandomBot
from wingspan.expansions import core
from wingspan.game import GameState
from wingspan.goal import GoalBoardColor
from wingspan.player import TerminalUser

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)

    game = GameState()
    game.setup([TerminalUser(), RandomBot()], [core], GoalBoardColor.GREEN)
    game.play_game()
