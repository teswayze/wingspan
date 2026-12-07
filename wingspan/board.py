from __future__ import annotations

import logging
import typing as ty
from dataclasses import dataclass, field

from wingspan.ability import AbilityColor
from wingspan.bird import Bird, Habitat
from wingspan.bonus import BonusCard
from wingspan.food import Food
from wingspan.player import Player

if ty.TYPE_CHECKING:
    from wingspan.game import GameState

_LOGGER = logging.getLogger(__name__)


@dataclass
class BirdState:
    bird: Bird
    eggs: int = 0
    cached_food: int = 0
    tucked_cards: int = 0
    pink_available: bool = False


class Board:
    def __init__(self):
        self.rows = {
            Habitat.FOREST: [],
            Habitat.GRASSLAND: [],
            Habitat.WETLANDS: [],
        }

    def all_birds(self) -> list[BirdState]:
        return [bird_state for row in self.rows.values() for bird_state in row]

    def num_eggs(self) -> int:
        return sum(bird_state.eggs for bird_state in self.all_birds())

    def num_tucked(self) -> int:
        return sum(bird_state.tucked_cards for bird_state in self.all_birds())

    def num_cached(self) -> int:
        return sum(bird_state.cached_food for bird_state in self.all_birds())

    def can_play(self, habitat_list: list[Habitat]) -> bool:
        egg_count = self.num_eggs()
        for habitat in habitat_list:
            num_birds = len(self.rows[habitat])
            if num_birds == 0:
                return True
            if num_birds <= 2 and egg_count >= 1:
                return True
            if num_birds <= 4 and egg_count >= 2:
                return True
        return False

    def lay_egg(self, player: Player, *conditions: ty.Callable[[BirdState], bool]) -> BirdState | None:
        birds_with_space = {
            bird_state.bird.name: bird_state 
            for bird_state in self.all_birds() 
            if bird_state.eggs < bird_state.bird.nest_size
            and all(condition(bird_state) for condition in conditions)
        }
        if len(birds_with_space) == 0:
            _LOGGER.info(f"{player.name()} has no{" qualifying" if len(conditions) > 0 else ""} birds with space for eggs")
            return None
        selected_bird_name = player.decide_if_multiple("Choose a bird to lay an egg on", list(birds_with_space.keys()))
        _LOGGER.info(f"{player.name()} lays an egg on {selected_bird_name}")
        birds_with_space[selected_bird_name].eggs += 1
        return birds_with_space[selected_bird_name]

    def discard_egg(self, player: Player, *conditions: ty.Callable[[BirdState], bool]) -> bool:
        birds_with_eggs = {
            bird_state.bird.name: bird_state 
            for bird_state in self.all_birds() 
            if bird_state.eggs > 0
            and all(condition(bird_state) for condition in conditions)
        }
        if len(birds_with_eggs) == 0:
            assert len(conditions) > 0, "Should check num_eggs before calling"
            return False

        selected_bird_name = player.decide_if_multiple("Choose a bird to discard an egg from", list(birds_with_eggs.keys()))
        _LOGGER.info(f"{player.name()} discards an egg from {selected_bird_name}")
        birds_with_eggs[selected_bird_name].eggs -= 1
        return True

    def disable_pink_abilities(self):
        for bird_state in self.all_birds():
            bird_state.pink_available = False

    def enable_pink_abilities(self):
        for bird_state in self.all_birds():
            bird_state.pink_available = True

    def habitat_of(self, bird_state: BirdState) -> Habitat:
        for habitat, states in self.rows.items():
            if bird_state in states:
                return habitat
        raise ValueError(f"Could not find state with {bird_state.bird.name}")


@dataclass
class PublicPlayerState:
    name: str
    food: list[Food]
    num_birds_in_hand: int
    num_bonus_cards: int
    board: Board
    actions_left: int
    end_of_round_scores: list[int]
    end_of_turn_discards: int


@dataclass
class SetupDiscards:
    birds: list[Bird]
    bonus_card: BonusCard


@dataclass
class PlayerState:
    player: Player
    food: list[Food]
    birds_in_hand: list[Bird]
    bonus_cards: list[BonusCard]
    board: Board = field(default_factory=Board)
    actions_left: int = 8
    end_of_round_scores: list[int] = field(default_factory=list)
    end_of_turn_discards: int = 0

    def public(self) -> PublicPlayerState:
        return PublicPlayerState(
            name=self.player.name(),
            food=self.food,
            num_birds_in_hand=len(self.birds_in_hand),
            num_bonus_cards=len(self.bonus_cards),
            board=self.board,
            actions_left=self.actions_left,
            end_of_round_scores=self.end_of_round_scores,
            end_of_turn_discards=self.end_of_turn_discards,
        )

    def setup(self) -> SetupDiscards:
        discarded_birds = []
        discarded_bonus_card = None

        while len(self.food) + len(self.birds_in_hand) > 5 or len(self.bonus_cards) > 1:
            options = []
            if len(self.food) + len(self.birds_in_hand) > 5:
                options += [f.name for f in self.food] + [bird.name for bird in self.birds_in_hand]
            if len(self.bonus_cards) > 1:
                options += [card.name for card in self.bonus_cards]
            decision = self.player.decide("Discard until you have 5 food + birds and 1 bonus card", options)

            if decision in [f.name for f in self.food]:
                self.food.remove(Food[decision])
            elif decision in [bird.name for bird in self.birds_in_hand]:
                bird_to_discard = next(bird for bird in self.birds_in_hand if bird.name == decision)
                self.birds_in_hand.remove(bird_to_discard)
                discarded_birds.append(bird_to_discard)
            elif decision in [card.name for card in self.bonus_cards]:
                bc_to_discard = next(card for card in self.bonus_cards if card.name == decision)
                self.bonus_cards.remove(bc_to_discard)
                discarded_bonus_card = bc_to_discard

        return SetupDiscards(discarded_birds, discarded_bonus_card)


    def can_play_bird(self, bird: Bird) -> bool:
        return bird.food_cost.can_pay(self.food) and self.board.can_play(bird.habitats)

    def play_bird(self, bird: Bird, game_state: GameState, force_habitat: Habitat | None = None):
        # Select a habitat to play the bird in
        if force_habitat is None:
            habitat_options = [habitat for habitat in bird.habitats if self.board.can_play([habitat])]
            assert len(habitat_options) > 0, "No valid habitats to play the bird in"
            selected_habitat_name = self.player.decide_if_multiple(
                f"Choose a habitat to play {bird.name} in", 
                [habitat.name for habitat in habitat_options]
            )
            selected_habitat = Habitat[selected_habitat_name]
        else:
            assert force_habitat in bird.habitats, "Forced to an illegal habitat"
            selected_habitat = force_habitat

        # Pay the food cost
        bird.food_cost.pay(self.food, self.player)

        # Pay the egg cost
        num_birds_in_habitat = len(self.board.rows[selected_habitat])
        if num_birds_in_habitat >= 1:
            self.board.discard_egg(self.player)
        if num_birds_in_habitat >= 3:
            self.board.discard_egg(self.player)

        # Move from hand to board
        self.birds_in_hand.remove(bird)
        bird_state = BirdState(bird=bird)
        self.board.rows[selected_habitat].append(bird_state)
        _LOGGER.info(f"{self.player.name()} played {bird.name} in {selected_habitat.name}")

        # Trigger any pink abilities
        game_state.on_bird_played_in[selected_habitat](game_state)

        # Register the bird's pink ability if it has one
        if bird.ability.ability_color() == AbilityColor.PINK:
            bird.ability.trigger(game_state).register(bird_state, self)

        # Activate a white ability if the bird has one
        if bird.ability.ability_color() == AbilityColor.WHITE:
            if self.player.decide_yes_no(f"Activate {bird_state.bird.name} ability?"):
                _LOGGER.info(f"Activating {bird_state.bird.name} ability")
                bird.ability.activate(bird_state, self, game_state)
            else:
                _LOGGER.info(f"Skipping {bird_state.bird.name} ability")

    def discard_bird(self, game_state: GameState):
        assert len(self.birds_in_hand) > 0, "No birds in hand to discard"
        discarded_bird = self.player.decide_on_bird_to_remove("Choose a bird to discard", self.birds_in_hand)
        game_state.discarded_birds.append(discarded_bird)
        _LOGGER.info(f"{self.player.name()} discarded {discarded_bird.name}")

    def tuck_from_hand(self, bird_state: BirdState) -> bool:
        if len(self.birds_in_hand) == 0:
            _LOGGER.info('No cards to tuck')
            return False

        self.player.decide_on_bird_to_remove("Choose a bird to tuck", self.birds_in_hand)

        bird_state.tucked_cards += 1
        _LOGGER.info(f'{self.player.name()} tucked one card behind {bird_state.bird.name}')
        return True


    def discard_food(self):
        assert len(self.food) > 0, "No food to discard"
        food_to_discard_name = self.player.decide_if_multiple(
            "Choose a food to discard", 
            [food.name for food in set(self.food)]
        )
        food_to_discard = Food[food_to_discard_name]
        self.food.remove(food_to_discard)
        _LOGGER.info(f"{self.player.name()} discarded {food_to_discard.name}")

    def activate_brown_abilities(self, habitat: Habitat, game_state: GameState):
        for bird_state in self.board.rows[habitat][::-1]:  # Activate from right to left
            if bird_state.bird.ability.ability_color() == AbilityColor.BROWN:
                if self.player.decide_yes_no(f"Activate {bird_state.bird.name} ability?"):
                    _LOGGER.info(f"Activating {bird_state.bird.name} ability")
                    bird_state.bird.ability.activate(bird_state, self, game_state)
                else:
                    _LOGGER.info(f"Skipping {bird_state.bird.name} ability")

    def gain_food_action(self, game_state: GameState):
        num_birds = len(self.board.rows[Habitat.FOREST])
        num_food = num_birds // 2 + 1
        food_gained = []
        for _ in range(num_food):
            food = game_state.birdfeeder.gain_food(self.player)
            food_gained.append(food)
            self.food.append(food)

        if (  # Option to discard a bird to gain an extra food
            num_birds % 2 == 1 
            and len(self.birds_in_hand) > 0
            and self.player.decide_yes_no("Discard a bird to gain an extra food?")
        ):
            _LOGGER.info(f"{self.player.name()} discards a bird to gain an extra food")
            self.discard_bird(game_state)
            food = game_state.birdfeeder.gain_food(self.player)
            food_gained.append(food)
            self.food.append(food)

        for food in set(food_gained):
            game_state.on_food_gained_from_action[food](game_state)

        self.activate_brown_abilities(Habitat.FOREST, game_state)

    def lay_eggs_action(self, game_state: GameState):
        num_birds = len(self.board.rows[Habitat.GRASSLAND])
        num_eggs = num_birds // 2 + 2
        for _ in range(num_eggs):
            self.board.lay_egg(self.player)

        if (  # Option to discard food to lay an extra egg
            num_birds % 2 == 1 
            and len(self.food) > 0
            and self.player.decide_yes_no("Discard a food to lay an extra egg?")
        ):
            _LOGGER.info(f"{self.player.name()} discards a food to lay an extra egg")
            self.discard_food()
            self.board.lay_egg(self.player)

        game_state.on_lay_eggs_action(game_state)

        self.activate_brown_abilities(Habitat.GRASSLAND, game_state)

    def draw_bird_cards_action(self, game_state: GameState):
        num_birds = len(self.board.rows[Habitat.WETLANDS])
        num_cards = num_birds // 2 + 1
        for _ in range(num_cards):
            self.birds_in_hand.append(game_state.draw_bird(self.player))

        if (  # Option to discard an egg to draw an extra bird card
            num_birds % 2 == 1 
            and self.board.num_eggs() > 0
            and self.player.decide_yes_no("Discard an egg to draw an extra bird card?")
        ):
            _LOGGER.info(f"{self.player.name()} discards an egg to draw an extra card")
            self.board.discard_egg(self.player)
            self.birds_in_hand.append(game_state.draw_bird(self.player))

        self.activate_brown_abilities(Habitat.WETLANDS, game_state)

    def take_turn(self, game_state: GameState):
        assert self.actions_left > 0, "No actions left"
        self.board.disable_pink_abilities()

        _LOGGER.info(f"{self.player.name()}'s turn")

        options = ["GAIN_FOOD", "LAY_EGGS", "DRAW_BIRD_CARDS"]
        prompt = "Choose an action"
        for bird in self.birds_in_hand:
            if self.can_play_bird(bird):
                prompt = "Choose an action or bird to play"
                options.append(bird.name)

        action = self.player.decide(prompt, options)
        if action == "GAIN_FOOD":
            self.gain_food_action(game_state)
        elif action == "LAY_EGGS":
            self.lay_eggs_action(game_state)
        elif action == "DRAW_BIRD_CARDS":
            self.draw_bird_cards_action(game_state)
        else:
            bird_to_play = next(bird for bird in self.birds_in_hand if bird.name == action)
            self.play_bird(bird_to_play, game_state)

        _LOGGER.info(f"End of {self.player.name()}'s turn")
        for _ in range(self.end_of_turn_discards):
            if len(self.birds_in_hand) > 0:
                self.discard_bird(game_state)
        self.end_of_turn_discards = 0

        self.actions_left -= 1
        game_state.refill_bird_tray()
        self.board.enable_pink_abilities()

    def end_of_game_score(self) -> int:
        _LOGGER.info(f"Scoring breakdown for {self.player.name()}")
        total = 0

        bird_points = [bird_state.bird.points for bird_state in self.board.all_birds()]
        _LOGGER.info(f"Bird points: {sum(bird_points)} ({'+'.join(str(p) for p in bird_points)})")
        total += sum(bird_points)

        for bonus_card in self.bonus_cards:
            points = bonus_card.score(self)
            _LOGGER.info(f"Bonus card {bonus_card.name}: {points} points")
            total += points

        _LOGGER.info(f"End of round points: {sum(self.end_of_round_scores)} ({'+'.join(str(p) for p in self.end_of_round_scores)})")
        total += sum(self.end_of_round_scores)

        eggs = self.board.num_eggs()
        _LOGGER.info(f"Egg points: {eggs}")
        total += eggs

        tucked_cards = self.board.num_tucked()
        _LOGGER.info(f"Tucked cards: {tucked_cards}")
        total += tucked_cards

        cached_foods = self.board.num_cached()
        _LOGGER.info(f"Cached foods: {cached_foods}")
        total += cached_foods

        return total
