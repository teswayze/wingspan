from wingspan.bird import Habitat, NestType
from wingspan.board import PlayerState
from wingspan.goal import EndOfRoundGoal, GoalTile


class EggsInNestType(EndOfRoundGoal):
    def __init__(self, nest_type: NestType):
        self.nest_type = nest_type

    def description(self) -> str:
        return f"Number of eggs in {self.nest_type.name} nests"

    def score(self, player_state: PlayerState) -> int:
        return sum(
            bird_state.eggs
            for bird_state in player_state.board.all_birds()
            if bird_state.bird.nest_type in [self.nest_type, NestType.STAR]
        )


class NestsOfTypeWithEgg(EndOfRoundGoal):
    def __init__(self, nest_type: NestType):
        self.nest_type = nest_type

    def description(self) -> str:
        return f"Number of {self.nest_type.name} nests with an egg"

    def score(self, player_state: PlayerState) -> int:
        return len(
            [
                bird_state
                for bird_state in player_state.board.all_birds()
                if bird_state.bird.nest_type in [self.nest_type, NestType.STAR] and bird_state.eggs > 0
            ]
        )


class BirdsInHabitat(EndOfRoundGoal):
    def __init__(self, habitat: Habitat):
        self.habitat = habitat

    def description(self) -> str:
        return f"Number of birds in {self.habitat.name}"

    def score(self, player_state: PlayerState) -> int:
        return len(player_state.board.rows[self.habitat])


class EggsInHabitat(EndOfRoundGoal):
    def __init__(self, habitat: Habitat):
        self.habitat = habitat

    def description(self) -> str:
        return f"Number of eggs in {self.habitat.name}"

    def score(self, player_state: PlayerState) -> int:
        return sum(bird_state.eggs for bird_state in player_state.board.rows[self.habitat])


class TotalBirds(EndOfRoundGoal):
    def description(self) -> str:
        return "Total number of birds"

    def score(self, player_state: PlayerState) -> int:
        return len(player_state.board.all_birds())


class SetsOfEggsInEachHabitat(EndOfRoundGoal):
    def description(self) -> str:
        return "Sets of eggs in each habitat"

    def score(self, player_state: PlayerState) -> int:
        return min(
            sum(bird_state.eggs for bird_state in player_state.board.rows[habitat])
            for habitat in [Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS]
        )


GOAL_TILES = [
    GoalTile(front=EggsInNestType(NestType.PLATFORM), back=NestsOfTypeWithEgg(NestType.PLATFORM)),
    GoalTile(front=EggsInNestType(NestType.BOWL), back=NestsOfTypeWithEgg(NestType.BOWL)),
    GoalTile(front=EggsInNestType(NestType.CAVITY), back=NestsOfTypeWithEgg(NestType.CAVITY)),
    GoalTile(front=EggsInNestType(NestType.GROUND), back=NestsOfTypeWithEgg(NestType.GROUND)),
    GoalTile(front=BirdsInHabitat(Habitat.FOREST), back=EggsInHabitat(Habitat.FOREST)),
    GoalTile(front=BirdsInHabitat(Habitat.GRASSLAND), back=EggsInHabitat(Habitat.GRASSLAND)),
    GoalTile(front=BirdsInHabitat(Habitat.WETLANDS), back=EggsInHabitat(Habitat.WETLANDS)),
    GoalTile(front=TotalBirds(), back=SetsOfEggsInEachHabitat()),
]
