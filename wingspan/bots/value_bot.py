"""A bot that does whatever improves its position the most, as judged by the position-value model.

Every choice it understands is scored as the points it adds right now (an egg is a point, a played bird is worth its
printed points less the eggs it costs) plus the change in the model's expected future points, which is where food, cards
in hand, birds on the board and nest space get traded off against each other. Anything else (bird powers, which food or
tray card to take, where to lay an egg...) is left to the random bot it extends.

The model is fitted at the end of rounds, so it is applied here as if the current round were about to end. That
undervalues resources early in a round, and in round 4 (where no model exists) the round 3 model stands in.
"""

import random
import time

from wingspan.bird import Bird, Habitat
from wingspan.board import Action, PlayerState
from wingspan.bots.random_bot import RandomBot
from wingspan.game import GameState
from wingspan.player import BinaryAnswer
from wingspan.position_value.features import FITTED_ROUNDS, HABITAT_FEATURE, Resources, is_repeating_power
from wingspan.position_value.inference import PositionValueModel

# The prompts the engine uses for the decisions this bot makes (a test checks that they still all come up in games)
CHOOSE_ACTION = "Choose an action"
CHOOSE_BIRD_TO_PLAY = "Choose a bird to play"
CHOOSE_HABITAT_PREFIX = "Choose a habitat to play "
DISCARD_BIRD_FOR_FOOD = "Discard a bird to gain an extra food?"
DISCARD_FOOD_FOR_EGG = "Discard a food to lay an extra egg?"
DISCARD_EGG_FOR_CARD = "Discard an egg to draw an extra bird card?"
CHOOSE_BIRD_TO_DISCARD = "Choose a bird to discard"


def _best[T](items: list[T], values: list[float]) -> T:
    """The item with the highest value, ties broken at random"""
    return max(zip(items, values), key=lambda pair: (pair[1], random.random()))[0]


class ValueBot(RandomBot):
    def __init__(self, name: str = "Value", model: PositionValueModel | None = None):
        super().__init__(name)
        self.model = model if model is not None else PositionValueModel.from_file()
        self._game: GameState | None = None

    def attach_game_state(self, game_state: GameState):
        self._game = game_state

    # ---- Reading the game ----------------------------------------------------------------------------------------

    def _me(self) -> PlayerState:
        assert self._game is not None, "ValueBot needs the game state (attach_game_state)"
        return next(player_state for player_state in self._game.player_states if player_state.player is self)

    def _round(self) -> int:
        assert self._game is not None
        return min(self._game.current_round, max(FITTED_ROUNDS))

    def _change(self, resources: Resources, points: int = 0, **changes: int) -> float:
        """Points gained right now, plus the change in expected future points, from changing the named resources"""
        return points + self.model.delta(resources, self._round(), **changes)

    # ---- What each thing is worth --------------------------------------------------------------------------------

    def _gain_food_value(self, resources: Resources) -> float:
        birds = resources.birds_forest
        food = birds // 2 + 1
        value = self._change(resources, food=food)
        if birds % 2 == 1 and resources.hand > 0:  # may trade a card in for one more
            value += max(0.0, self._change(resources.plus(food=food), food=1, hand=-1))
        return value

    def _lay_eggs_value(self, resources: Resources) -> float:
        birds = resources.birds_grassland
        eggs = min(birds // 2 + 2, resources.free_nest_space)
        value = self._change(resources, points=eggs, eggs=eggs, free_nest_space=-eggs)
        after = resources.plus(eggs=eggs, free_nest_space=-eggs)
        if birds % 2 == 1 and after.food > 0 and after.free_nest_space > 0:  # may trade a food in for one more
            value += max(0.0, self._change(after, points=1, eggs=1, free_nest_space=-1, food=-1))
        return value

    def _draw_cards_value(self, resources: Resources) -> float:
        birds = resources.birds_wetlands
        cards = birds // 2 + 1
        value = self._change(resources, hand=cards)
        if birds % 2 == 1 and resources.eggs > 0:  # may trade an egg in for one more
            value += max(0.0, self._change(resources.plus(hand=cards), points=-1, hand=1, eggs=-1, free_nest_space=1))
        return value

    def _play_bird_value(self, player_state: PlayerState, resources: Resources, bird: Bird, habitat: Habitat) -> float:
        birds_in_habitat = len(player_state.board.rows[habitat])
        egg_cost = (birds_in_habitat >= 1) + (birds_in_habitat >= 3)
        return self._change(
            resources,
            points=bird.points - egg_cost,
            food=-bird.food_cost.num_food_paid(player_state.food),
            hand=-1,
            eggs=-egg_cost,
            free_nest_space=bird.nest_size + egg_cost,
            brown_or_pink_birds=int(is_repeating_power(bird)),
            **{HABITAT_FEATURE[habitat]: 1},
        )

    @staticmethod
    def _legal_habitats(player_state: PlayerState, bird: Bird) -> list[Habitat]:
        return [habitat for habitat in bird.habitats if player_state.board.can_play([habitat])]

    def _best_play_value(self, player_state: PlayerState, resources: Resources) -> float:
        return max(
            self._play_bird_value(player_state, resources, bird, habitat)
            for bird in player_state.birds_in_hand
            if player_state.can_play_bird(bird)
            for habitat in self._legal_habitats(player_state, bird)
        )

    # ---- Decisions -----------------------------------------------------------------------------------------------

    def _choose_action(self, options: list[Action]) -> Action:
        player_state = self._me()
        resources = Resources.of(player_state)
        value_of = {
            Action.GAIN_FOOD: lambda: self._gain_food_value(resources),
            Action.LAY_EGGS: lambda: self._lay_eggs_value(resources),
            Action.DRAW_BIRD_CARDS: lambda: self._draw_cards_value(resources),
            Action.PLAY_A_BIRD: lambda: self._best_play_value(player_state, resources),
        }
        return _best(options, [value_of[option]() for option in options])

    def _choose_bird_to_play(self, birds: list[Bird]) -> Bird:
        player_state = self._me()
        resources = Resources.of(player_state)
        values = [
            max(
                self._play_bird_value(player_state, resources, bird, habitat)
                for habitat in self._legal_habitats(player_state, bird)
            )
            for bird in birds
        ]
        return _best(birds, values)

    def _choose_habitat(self, bird_name: str, habitats: list[Habitat]) -> Habitat:
        player_state = self._me()
        resources = Resources.of(player_state)
        bird = next(bird for bird in player_state.birds_in_hand if bird.name == bird_name)
        return _best(habitats, [self._play_bird_value(player_state, resources, bird, h) for h in habitats])

    def _trade_in_is_worth_it(self, prompt: str) -> bool:
        resources = Resources.of(self._me())
        if prompt == DISCARD_BIRD_FOR_FOOD:
            return self._change(resources, food=1, hand=-1) > 0
        if prompt == DISCARD_FOOD_FOR_EGG:
            return resources.free_nest_space > 0 and self._change(resources, 1, eggs=1, free_nest_space=-1, food=-1) > 0
        assert prompt == DISCARD_EGG_FOR_CARD
        return self._change(resources, points=-1, hand=1, eggs=-1, free_nest_space=1) > 0

    def _decide_by_value(self, prompt: str, options: list):
        """The choice, or None if this isn't a decision the bot values"""
        if prompt == CHOOSE_ACTION:
            return self._choose_action(options)
        if prompt == CHOOSE_BIRD_TO_PLAY:
            return self._choose_bird_to_play(options)
        if prompt.startswith(CHOOSE_HABITAT_PREFIX):
            return self._choose_habitat(prompt.removeprefix(CHOOSE_HABITAT_PREFIX).removesuffix(" in"), options)
        if prompt in (DISCARD_BIRD_FOR_FOOD, DISCARD_FOOD_FOR_EGG, DISCARD_EGG_FOR_CARD):
            return BinaryAnswer.YES if self._trade_in_is_worth_it(prompt) else BinaryAnswer.NO
        if prompt == CHOOSE_BIRD_TO_DISCARD:
            # The model only counts cards, so keep the ones worth the most points
            return _best(options, [-bird.points for bird in options])
        return None

    def decide(self, prompt, options):
        start = time.perf_counter()
        choice = self._decide_by_value(prompt, options)
        if choice is None:
            return super().decide(prompt, options)
        self._total_time += time.perf_counter() - start
        return choice
