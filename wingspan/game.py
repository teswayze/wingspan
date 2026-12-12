import logging
import random
import types
from dataclasses import dataclass, field
from enum import Enum

from wingspan.ability import Trigger
from wingspan.bird import Bird, Habitat
from wingspan.board import PlayerState, PublicPlayerState
from wingspan.bonus import BonusCard
from wingspan.food import Birdfeeder, Food
from wingspan.goal import EndOfRoundGoal, GoalBoardColor
from wingspan.player import Player

_LOGGER = logging.getLogger(__name__)


@dataclass
class PlayerView:
    bird_tray: list[Bird]
    birdfeeder: Birdfeeder
    end_of_round_goals: list[EndOfRoundGoal]
    current_round: int
    goal_board_color: GoalBoardColor
    discarded_birds: list[Bird]
    discarded_bonus_cards: list[BonusCard]
    own_player_state: PlayerState
    other_player_states: list[PublicPlayerState]


class DrawFromDeck(Enum):
    DRAW_FROM_DECK = 1


@dataclass
class GameState:
    bird_deck: list[Bird] = field(default_factory=list)
    bird_tray: list[Bird] = field(default_factory=list)
    birdfeeder: Birdfeeder = field(default_factory=Birdfeeder)
    end_of_round_goals: list[EndOfRoundGoal] = field(default_factory=list)
    current_round: int = 1
    bonus_deck: list[BonusCard] = field(default_factory=list)
    player_states: list[PlayerState] = field(default_factory=list)
    goal_board_color: GoalBoardColor = GoalBoardColor.BLUE
    discarded_birds: list[Bird] = field(default_factory=list)
    discarded_bonus_cards: list[BonusCard] = field(default_factory=list)

    # Triggers for pink cards
    on_lay_eggs_action: Trigger = field(default_factory=Trigger)
    on_successful_hunt: Trigger = field(default_factory=Trigger)
    on_bird_played_in: dict[Habitat, Trigger] = field(default_factory=lambda: {h: Trigger() for h in Habitat})
    on_food_gained_from_action: dict[Food, Trigger] = field(default_factory=lambda: {f: Trigger() for f in Food})

    def refill_bird_tray(self):
        while len(self.bird_tray) < 3:
            bird = self.draw_bird_from_deck()
            self.bird_tray.append(bird)
            _LOGGER.info(f"Added {bird.name} to bird tray")

    def draw_bird_from_deck(self) -> Bird:
        if len(self.bird_deck) == 0:
            _LOGGER.info(f"Deck is empty! Shuffling {len(self.discarded_birds)} to form new deck")
            self.bird_deck = self.discarded_birds
            self.discarded_birds = []
            random.shuffle(self.bird_deck)
        return self.bird_deck.pop()

    def draw_bonus_card_from_deck(self) -> BonusCard:
        if len(self.bonus_deck) == 0:
            _LOGGER.info(f"Bonus deck is empty! Shuffling {len(self.discarded_bonus_cards)} to form new deck")
            self.bonus_deck = self.discarded_bonus_cards
            self.discarded_bonus_cards = []
            random.shuffle(self.bonus_deck)
        return self.bonus_deck.pop()

    def draw_bird(self, player: Player) -> Bird:
        decision = player.decide_if_multiple(
            "Choose a bird from tray or draw from deck",
            self.bird_tray + [DrawFromDeck.DRAW_FROM_DECK],
        )

        if decision == DrawFromDeck.DRAW_FROM_DECK:
            _LOGGER.info(f"{player.name()} drew a bird card from the deck")
            bird = self.draw_bird_from_deck()
            player.receive_whisper(f"You drew {bird.name} from the deck")
            return bird
        else:
            self.bird_tray.remove(decision)
            _LOGGER.info(f"{player.name()} chose {decision.name} from the tray")
            return decision

    def player_order_starting_with(self, player_state: PlayerState) -> list[PlayerState]:
        assert player_state in self.player_states

        all_players = list(self.player_states)
        while all_players[0] != player_state:
            all_players = all_players[1:] + [all_players[0]]

        return all_players

    def view_from_perspective(self, player: Player) -> PlayerView:
        player_state = next(ps for ps in self.player_states if ps.player is player)
        own, *others = self.player_order_starting_with(player_state)
        return PlayerView(
            bird_tray=self.bird_tray,
            birdfeeder=self.birdfeeder,
            end_of_round_goals=self.end_of_round_goals,
            current_round=self.current_round,
            goal_board_color=self.goal_board_color,
            discarded_birds=self.discarded_birds,
            discarded_bonus_cards=self.discarded_bonus_cards,
            own_player_state=own,
            other_player_states=[other.public() for other in others],
        )

    def setup(self, players: list[Player], expansion_sets: list[types.ModuleType], goal_board_color: GoalBoardColor):
        names = [player.name() for player in players]
        if len(set(names)) != len(names):
            raise ValueError(f"Players must have distinct names (scores are reported by name), got {names}")

        self.discarded_birds = []
        self.bird_deck = [bird for expansion_set in expansion_sets for bird in expansion_set.BIRDS]
        random.shuffle(self.bird_deck)
        self.bird_tray: list[Bird] = []
        self.refill_bird_tray()

        self.goal_board_color = goal_board_color
        all_goal_tiles = [goal_tile for expansion_set in expansion_sets for goal_tile in expansion_set.GOAL_TILES]
        random.shuffle(all_goal_tiles)
        self.end_of_round_goals = [random.choice([tile.front, tile.back]) for tile in all_goal_tiles[:4]]
        _LOGGER.info(f"End of round goals: \t\n{'\t\n'.join([goal.description() for goal in self.end_of_round_goals])}")
        self.current_round = 1

        self.discarded_bonus_cards = []
        self.bonus_deck = [bonus_card for expansion_set in expansion_sets for bonus_card in expansion_set.BONUS_CARDS]
        random.shuffle(self.bonus_deck)

        self.player_states = []
        for player in players:
            player.set_game_view_handle(self.view_from_perspective)
            player.attach_game_state(self)
            self.player_states.append(
                PlayerState(
                    player=player,
                    food=[Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE],
                    birds_in_hand=[self.draw_bird_from_deck() for _ in range(5)],
                    bonus_cards=[self.draw_bonus_card_from_deck() for _ in range(2)],
                )
            )

        discards = [ps.setup() for ps in self.player_states]

        for ps, disc in zip(self.player_states, discards):
            _LOGGER.info(
                f"{ps.player.name()} starts with {', '.join(f.name for f in ps.food)} and {len(ps.birds_in_hand)} birds"
            )
            _LOGGER.info(
                f"{ps.player.name()} discarded {', '.join([disc.bonus_card.name] + [b.name for b in disc.birds])}"
            )
            self.discarded_birds.extend(disc.birds)
            self.discarded_bonus_cards.append(disc.bonus_card)

        random.shuffle(self.player_states)
        _LOGGER.info(f"Player order: {', '.join([player_state.player.name() for player_state in self.player_states])}")

    def play_round(self):
        while self.player_states[0].actions_left > 0:
            _LOGGER.info(f"{self.player_states[0].actions_left} turns left in round {self.current_round}")
            for player_state in self.player_states:
                assert player_state.actions_left > 0, "No actions left"
                player_state.take_turn(self)

        _LOGGER.info(f"End of round {self.current_round}")

        self.end_of_round_goals[self.current_round - 1].score_for_all_players(
            self.goal_board_color, self.current_round, self.player_states
        )

        if self.current_round < 4:
            # Rotate first player
            self.player_states.append(self.player_states.pop(0))
            _LOGGER.info(
                f"New turn order: {', '.join([player_state.player.name() for player_state in self.player_states])}"
            )

            # Reset bird tray (the old cards go to the discard pile)
            self.discarded_birds.extend(self.bird_tray)
            self.bird_tray = []
            self.refill_bird_tray()

            # Reset actions left
            self.current_round += 1
            for player_state in self.player_states:
                player_state.actions_left = 9 - self.current_round

    def play_game(self) -> dict[str, int]:
        _LOGGER.info("Starting game")
        try:
            for _ in range(4):
                self.play_round()
        except BaseException as error:
            for player_state in self.player_states:
                player_state.player.game_aborted(error)
            raise
        _LOGGER.info("Game ended")
        final_scores = [(state.player, state.end_of_game_score()) for state in self.player_states]
        scores = sorted([(score, player.name()) for player, score in final_scores])
        _LOGGER.info(f"Final scores: \t\n{'\t\n'.join([f'{name}: {score}' for score, name in scores])}")
        for player, _ in final_scores:
            player.game_over(final_scores)

        return {player_name: score for score, player_name in scores}
