import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum

from wingspan.board import PlayerState

_LOGGER = logging.getLogger(__name__)


class GoalBoardColor(Enum):
    BLUE = 1
    GREEN = 2


class EndOfRoundGoal(ABC):
    @abstractmethod
    def description(self) -> str:
        pass

    @abstractmethod
    def score(self, player_state: PlayerState) -> int:
        pass

    def score_for_all_players(self, board_color: GoalBoardColor, round_number: int, player_states: list[PlayerState]):
        _LOGGER.info(f"Scoring end of round goal: {self.description()}")
        if board_color == GoalBoardColor.BLUE:
            for player_state in player_states:
                score = self.score(player_state)
                points = min(5, score)
                _LOGGER.info(f"{player_state.player.name()}: {score} -> {points} points")
                player_state.end_of_round_scores.append(points)
        else:
            assert len(player_states) >= 2
            if len(player_states) == 2:
                scores_by_rank = [round_number + 3, round_number]
            else:
                scores_by_rank = [round_number + 3, round_number, round_number - 1] + [0] * (len(player_states) - 3)

            raw_scores = [(player_state, self.score(player_state)) for player_state in player_states]
            raw_scores.sort(key=lambda x: x[1], reverse=True)
            while len(raw_scores) > 0 and raw_scores[0][1] > 0 and scores_by_rank[0] > 0:
                score = raw_scores[0][1]
                tied_players = [player_state for player_state, player_score in raw_scores if player_score == score]
                n = len(tied_players)
                points_awarded = sum(scores_by_rank[:n]) // n
                for player_state in tied_players:
                    player_state.end_of_round_scores.append(points_awarded)
                    _LOGGER.info(f"{player_state.player.name()}: {score} -> {points_awarded} points")

                raw_scores = raw_scores[n:]
                scores_by_rank = scores_by_rank[n:]

            for player_state, score in raw_scores:
                player_state.end_of_round_scores.append(0)
                _LOGGER.info(f"{player_state.player.name()}: {score} -> 0 points")


@dataclass
class GoalTile:
    front: EndOfRoundGoal
    back: EndOfRoundGoal
