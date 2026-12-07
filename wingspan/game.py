import logging
import random
import typing as ty
from dataclasses import dataclass, field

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
    own_player_state: PlayerState
    other_player_states: list[PublicPlayerState]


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
            _LOGGER.info(f'Deck is empty! Shuffling {len(self.discarded_birds)} to form new deck')
            self.bird_deck = self.discarded_birds
            self.discarded_birds = []
            random.shuffle(self.bird_deck)
        return self.bird_deck.pop()

    def draw_bird(self, player: Player) -> Bird:
        decision = player.decide_if_multiple(
            "Choose a bird from tray or draw from deck", 
            [bird.name for bird in self.bird_tray] + ["DECK"],
        )

        if decision == "DECK":
            _LOGGER.info(f"{player.name()} drew a bird card from the deck")
            bird = self.draw_bird_from_deck()
            player.receive_whisper(f"You drew {bird.name} from the deck")
            return bird
        else:
            bird = next(bird for bird in self.bird_tray if bird.name == decision)
            self.bird_tray.remove(bird)
            _LOGGER.info(f"{player.name()} chose {bird.name} from the tray")
            return bird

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
            own_player_state=own,
            other_player_states=[other.public() for other in others],
        )

    def setup(self, players: list[Player], expansion_sets: list[ty.types.ModuleType], goal_board_color: GoalBoardColor):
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

        self.bonus_deck = [bonus_card for expansion_set in expansion_sets for bonus_card in expansion_set.BONUS_CARDS]
        random.shuffle(self.bonus_deck)

        for player in players:
            player.set_game_view_handle(self.view_from_perspective)

        all_player_states = []
        all_discarded_birds = []
        log_lines = []
        for player in players:
            food = [Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE]
            bird_cards = [self.draw_bird_from_deck() for _ in range(5)]
            bonus_cards = [self.bonus_deck.pop() for _ in range(2)]

            discarded_birds = []
            discarded_bonus_cards = []
            while len(food) + len(bird_cards) > 5 or len(bonus_cards) > 1:
                options = []
                if len(food) + len(bird_cards) > 5:
                    options += [f.name for f in food] + [bird.name for bird in bird_cards]
                if len(bonus_cards) > 1:
                    options += [card.name for card in bonus_cards]
                decision = player.decide("Discard until you have 5 food + birds and 1 bonus card", options)

                if decision in [f.name for f in food]:
                    food.remove(Food[decision])
                elif decision in [bird.name for bird in bird_cards]:
                    bird_to_discard = next(bird for bird in bird_cards if bird.name == decision)
                    bird_cards.remove(bird_to_discard)
                    discarded_birds.append(bird_to_discard)
                elif decision in [card.name for card in bonus_cards]:
                    bc_to_discard = next(card for card in bonus_cards if card.name == decision)
                    bonus_cards.remove(bc_to_discard)
                    discarded_bonus_cards.append(bc_to_discard)

            discard_names = [bird.name for bird in discarded_birds] + [bc.name for bc in discarded_bonus_cards]
            log_lines.append(
                f"{player.name()} starts with {len(bird_cards)} bird cards and {'+'.join([f.name for f in food])}, "
                f"discarding:\n\t{'\n\t'.join(discard_names)}"
            )
            all_player_states.append(PlayerState(player=player, food=food, birds_in_hand=bird_cards, bonus_cards=bonus_cards))
            all_discarded_birds.extend(discarded_birds)

        for line in log_lines:
            _LOGGER.info(line)
        self.player_states = all_player_states
        self.discarded_birds = all_discarded_birds        

        random.shuffle(self.player_states)
        _LOGGER.info(f"Player order: {', '.join([player_state.player.name() for player_state in self.player_states])}")

    def play_round(self):
        while self.player_states[0].actions_left > 0:
            _LOGGER.info(f'{self.player_states[0].actions_left} turns left in round {self.current_round}')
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
            _LOGGER.info(f"New turn order: {', '.join([player_state.player.name() for player_state in self.player_states])}")

            # Reset bird tray (the old cards go to the discard pile)
            self.discarded_birds.extend(self.bird_tray)
            self.bird_tray = []
            self.refill_bird_tray()

            # Reset actions left
            self.current_round += 1
            for player_state in self.player_states:
                player_state.actions_left = 9 - self.current_round

    def play_game(self):
        _LOGGER.info("Starting game")
        for _ in range(4):
            self.play_round()
        _LOGGER.info("Game ended")
        scores = sorted([(state.end_of_game_score(), state.player.name()) for state in self.player_states])
        _LOGGER.info(f"Final scores: \t\n{'\t\n'.join([f'{name}: {score}' for score, name in scores])}")
