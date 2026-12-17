"""Do whatever improves a position the most, as judged by the position-value model.

Every choice it understands is scored as the points it adds right now (an egg is a point, a played bird is worth its
printed points less the eggs it costs) plus the change in the model's expected future points, which is where food, cards
in hand, birds on the board and nest space get traded off against each other. Anything else (bird powers, which food or
tray card to take, where to lay an egg...) is left to chance.

`ValuePolicy` makes these choices for whichever player it is told about, so it can also play every seat of a simulated
game (see ForkMonteCarloBot). `ValueBot` is a Player that uses it for itself and picks at random otherwise.

The model is fitted at the end of rounds, so it is applied here as if the current round were about to end. That
undervalues resources early in a round, and in round 4 (where no model exists) the round 3 model stands in.
"""

import random
import time
import typing as ty

from wingspan.bird import Bird, Habitat
from wingspan.board import Action, PlayerState
from wingspan.bots.random_bot import RandomBot
from wingspan.game import PlayerView
from wingspan.player import BinaryAnswer, Player
from wingspan.position_value.features import HABITAT_FEATURE, Resources, is_repeating_power
from wingspan.position_value.inference import PositionValueModel

# The prompts the engine uses for the decisions this bot makes (a test checks that they still all come up in games)
CHOOSE_ACTION = "Choose an action"
CHOOSE_BIRD_TO_PLAY = "Choose a bird to play"
CHOOSE_HABITAT_PREFIX = "Choose a habitat to play "
DISCARD_BIRD_FOR_FOOD = "Discard a bird to gain an extra food?"
DISCARD_FOOD_FOR_EGG = "Discard a food to lay an extra egg?"
DISCARD_EGG_FOR_CARD = "Discard an egg to draw an extra bird card?"


def _best[T](items: list[T], values: list[float]) -> T:
    """The item with the highest value, ties broken at random"""
    return max(zip(items, values), key=lambda pair: (pair[1], random.random()))[0]


class _Position:
    """One player's position at one moment, and what each thing they could do would be worth"""

    def __init__(self, model: PositionValueModel, player_state: PlayerState, current_round: int):
        self.model = model
        self.player_state = player_state
        self.resources = Resources.of(player_state)
        self.current_round = current_round

    def change(self, resources: Resources, points: int = 0, **changes: int) -> float:
        """Points gained right now, plus the change in expected future points, from changing the named resources"""
        return points + self.model.delta(resources, self.current_round, **changes)

    def gain_food_value(self) -> float:
        resources = self.resources
        birds = resources.birds_forest
        food = birds // 2 + 1
        value = self.change(resources, food=food)
        if birds % 2 == 1 and resources.hand > 0:  # may trade a card in for one more
            value += max(0.0, self.change(resources.plus(food=food), food=1, hand=-1))
        return value

    def lay_eggs_value(self) -> float:
        resources = self.resources
        birds = resources.birds_grassland
        eggs = min(birds // 2 + 2, resources.free_nest_space)
        value = self.change(resources, points=eggs, eggs=eggs, free_nest_space=-eggs)
        after = resources.plus(eggs=eggs, free_nest_space=-eggs)
        if birds % 2 == 1 and after.food > 0 and after.free_nest_space > 0:  # may trade a food in for one more
            value += max(0.0, self.change(after, points=1, eggs=1, free_nest_space=-1, food=-1))
        return value

    def draw_cards_value(self) -> float:
        resources = self.resources
        birds = resources.birds_wetlands
        cards = birds // 2 + 1
        value = self.change(resources, hand=cards)
        if birds % 2 == 1 and resources.eggs > 0:  # may trade an egg in for one more
            value += max(0.0, self.change(resources.plus(hand=cards), points=-1, hand=1, eggs=-1, free_nest_space=1))
        return value

    def play_bird_value(self, bird: Bird, habitat: Habitat) -> float:
        birds_in_habitat = len(self.player_state.board.rows[habitat])
        egg_cost = (birds_in_habitat >= 1) + (birds_in_habitat >= 3)
        return self.change(
            self.resources,
            points=bird.points - egg_cost,
            food=-bird.food_cost.num_food_paid(self.player_state.food),
            hand=-1,
            eggs=-egg_cost,
            free_nest_space=bird.nest_size + egg_cost,
            brown_or_pink_birds=int(is_repeating_power(bird)),
            **{HABITAT_FEATURE[habitat]: 1},
        )

    def legal_habitats(self, bird: Bird) -> list[Habitat]:
        return [habitat for habitat in bird.habitats if self.player_state.board.can_play([habitat])]

    def best_play_value(self) -> float:
        return max(
            self.play_bird_value(bird, habitat)
            for bird in self.player_state.birds_in_hand
            if self.player_state.can_play_bird(bird)
            for habitat in self.legal_habitats(bird)
        )

    def choose_action(self, options: list[Action]) -> Action:
        value_of = {
            Action.GAIN_FOOD: self.gain_food_value,
            Action.LAY_EGGS: self.lay_eggs_value,
            Action.DRAW_BIRD_CARDS: self.draw_cards_value,
            Action.PLAY_A_BIRD: self.best_play_value,
        }
        return _best(options, [value_of[option]() for option in options])

    def choose_bird_to_play(self, birds: list[Bird]) -> Bird:
        values = [max(self.play_bird_value(bird, habitat) for habitat in self.legal_habitats(bird)) for bird in birds]
        return _best(birds, values)

    def choose_habitat(self, bird_name: str, habitats: list[Habitat]) -> Habitat:
        bird = next(bird for bird in self.player_state.birds_in_hand if bird.name == bird_name)
        return _best(habitats, [self.play_bird_value(bird, habitat) for habitat in habitats])

    def trade_in_is_worth_it(self, prompt: str) -> bool:
        resources = self.resources
        if prompt == DISCARD_BIRD_FOR_FOOD:
            return self.change(resources, food=1, hand=-1) > 0
        if prompt == DISCARD_FOOD_FOR_EGG:
            return resources.free_nest_space > 0 and self.change(resources, 1, eggs=1, free_nest_space=-1, food=-1) > 0
        assert prompt == DISCARD_EGG_FOR_CARD
        return self.change(resources, points=-1, hand=1, eggs=-1, free_nest_space=1) > 0


class ValuePolicy:
    def __init__(self, model: PositionValueModel | None = None):
        self.model = model if model is not None else PositionValueModel.from_file()

    def decide(self, prompt: str, options: list, player_state: PlayerState, current_round: int):
        """The choice `player_state`'s owner should make, or None if this isn't a decision the policy values"""
        if prompt == CHOOSE_ACTION:
            return _Position(self.model, player_state, current_round).choose_action(options)
        if prompt == CHOOSE_BIRD_TO_PLAY:
            return _Position(self.model, player_state, current_round).choose_bird_to_play(options)
        if prompt.startswith(CHOOSE_HABITAT_PREFIX):
            bird_name = prompt.removeprefix(CHOOSE_HABITAT_PREFIX).removesuffix(" in")
            return _Position(self.model, player_state, current_round).choose_habitat(bird_name, options)
        if prompt in (DISCARD_BIRD_FOR_FOOD, DISCARD_FOOD_FOR_EGG, DISCARD_EGG_FOR_CARD):
            worth_it = _Position(self.model, player_state, current_round).trade_in_is_worth_it(prompt)
            return BinaryAnswer.YES if worth_it else BinaryAnswer.NO
        return None


class ValueBot(RandomBot):
    def __init__(self, name: str = "Value", model: PositionValueModel | None = None):
        super().__init__(name)
        self.policy = ValuePolicy(model)
        self._view_handle: ty.Callable[[Player], PlayerView] | None = None

    def set_game_view_handle(self, view_handle: ty.Callable[[Player], PlayerView]):
        self._view_handle = view_handle

    def view(self) -> PlayerView:
        assert self._view_handle is not None, "Must call set_game_view_handle before making decisions"
        return self._view_handle(self)

    def _decide_by_value(self, prompt: str, options: list):
        """The choice, or None if this isn't a decision the bot values"""
        view = self.view()
        return self.policy.decide(prompt, options, view.own_player_state, view.current_round)

    def decide(self, prompt, options):
        start = time.perf_counter()
        choice = self._decide_by_value(prompt, options)
        if choice is None:
            return super().decide(prompt, options)
        self._total_time += time.perf_counter() - start
        return choice
