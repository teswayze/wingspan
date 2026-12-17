"""Do whatever improves a position the most, as judged by the position-value model.

Every choice it understands is scored as the points it adds right now (an egg is a point, a played bird is worth its
printed points less the eggs it costs) plus the change in the model's expected future points, which is where food, cards
in hand, birds on the board and nest space get traded off against each other. Anything else (bird powers, which food or
tray card to take, where to lay an egg...) is left to chance.

Bird powers are valued the same way (see ability_value.py): when choosing an action, the powers of the birds in that
habitat are counted as part of what the action gets you, and each "Activate ... ability?" is answered by whether the
power is worth anything. A bird's white power is counted when choosing which bird to play and where.

The model is fitted at the end of rounds, so it is applied here as if the current round were about to end. That
undervalues resources early in a round, and in round 4 (where no model exists) the round 3 model stands in.
"""

import random
import time
import typing as ty

from wingspan.ability import AbilityColor
from wingspan.bird import Bird, Habitat
from wingspan.board import Action, BirdState
from wingspan.bots.ability_value import Effect, Situation, ability_effect, play_effect
from wingspan.bots.random_bot import RandomBot
from wingspan.game import PlayerView
from wingspan.player import BinaryAnswer, Player
from wingspan.position_value.features import Resources
from wingspan.position_value.inference import PositionValueModel

# The prompts the engine uses for the decisions this bot makes (a test checks that they still all come up in games)
CHOOSE_ACTION = "Choose an action"
CHOOSE_BIRD_TO_PLAY = "Choose a bird to play"
CHOOSE_HABITAT_PREFIX = "Choose a habitat to play "
DISCARD_BIRD_FOR_FOOD = "Discard a bird to gain an extra food?"
DISCARD_FOOD_FOR_EGG = "Discard a food to lay an extra egg?"
DISCARD_EGG_FOR_CARD = "Discard an egg to draw an extra bird card?"
ACTIVATE_PREFIX = "Activate "
ACTIVATE_SUFFIX = " ability?"
CACHE_PREFIX = "Cache the gained "


def _best[T](items: list[T], values: list[float]) -> T:
    """The item with the highest value, ties broken at random"""
    return max(zip(items, values), key=lambda pair: (pair[1], random.random()))[0]


class _Position:
    """One player's position at one moment, and what each thing they could do would be worth"""

    def __init__(self, model: PositionValueModel, view: PlayerView, use_abilities: bool = True):
        self.model = model
        self.view = view
        self.player_state = view.own_player_state
        self.resources = Resources.of(self.player_state)
        self.current_round = view.current_round
        self.use_abilities = use_abilities

    def change(self, resources: Resources, points: float = 0, **changes: int) -> float:
        """Points gained right now, plus the change in expected future points, from changing the named resources"""
        return points + self.model.delta(resources, self.current_round, **changes)

    def worth(self, effect: Effect, resources: Resources) -> tuple[float, Effect]:
        """What the best way to carry out `effect` is worth from `resources`, less what it gives the opponents (judged
        from each opponent's own position, so a power that feeds everyone is worth it to whoever has less), and which
        way that is. With several opponents it is the one who gains the most that counts."""
        rivals = [Resources.of_public(other) for other in self.view.other_player_states]

        def net(option: Effect) -> float:
            gain = self.change(resources, option.points, **option.changes)
            rival_gains = [
                self.change(rival, option.rival_points, **option.rival_changes)
                for rival in rivals
                if rival.can_change(**option.rival_changes)
            ]
            return gain - max(rival_gains, default=0.0)

        best = max([effect, *effect.alternatives], key=net)
        return net(best), best

    # Powers

    def ability_worth(self, bird_state: BirdState, resources: Resources) -> tuple[float, Effect]:
        bird = bird_state.bird
        habitat = self.player_state.board.habitat_of(bird_state)
        return self.worth(
            ability_effect(bird.ability, Situation(self.view, resources, bird, bird_state, habitat)), resources
        )

    def row_value(self, habitat: Habitat, resources: Resources) -> float:
        """What activating the brown powers in a habitat, right to left as the game does, is worth after an action"""
        total = 0.0
        for bird_state in reversed(self.player_state.board.rows[habitat]):
            if bird_state.bird.ability.ability_color() != AbilityColor.BROWN:
                continue
            value, effect = self.ability_worth(bird_state, resources)
            if value > 0:
                total += value
                resources = resources.plus(**effect.changes)
        return total

    def activation_is_worth_it(self, bird_name: str) -> bool | None:
        """Whether to activate the named power (None if there is no such bird on the board)"""
        bird_state = next((bs for bs in self.player_state.board.all_birds() if bs.bird.name == bird_name), None)
        if bird_state is None:
            return None
        return self.ability_worth(bird_state, self.resources)[0] > 0

    def caching_is_worth_it(self) -> bool:
        """Cache a food just taken from the feeder for a point, rather than keeping it?"""
        return 1 > self.change(self.resources, food=1)

    # Actions

    def action_extras(self, habitat: Habitat, resources: Resources) -> float:
        return self.row_value(habitat, resources) if self.use_abilities else 0.0

    def gain_food_value(self) -> float:
        resources = self.resources
        birds = resources.birds_forest
        food = birds // 2 + 1
        value = self.change(resources, food=food)
        after = resources.plus(food=food)
        if birds % 2 == 1 and resources.hand > 0:  # may trade a card in for one more
            trade = self.change(after, food=1, hand=-1)
            if trade > 0:
                value += trade
                after = after.plus(food=1, hand=-1)
        return value + self.action_extras(Habitat.FOREST, after)

    def lay_eggs_value(self) -> float:
        resources = self.resources
        birds = resources.birds_grassland
        eggs = min(birds // 2 + 2, resources.free_nest_space)
        value = self.change(resources, points=eggs, eggs=eggs, free_nest_space=-eggs)
        after = resources.plus(eggs=eggs, free_nest_space=-eggs)
        if birds % 2 == 1 and after.food > 0 and after.free_nest_space > 0:  # may trade a food in for one more
            trade = self.change(after, points=1, eggs=1, free_nest_space=-1, food=-1)
            if trade > 0:
                value += trade
                after = after.plus(eggs=1, free_nest_space=-1, food=-1)
        return value + self.action_extras(Habitat.GRASSLAND, after)

    def draw_cards_value(self) -> float:
        resources = self.resources
        birds = resources.birds_wetlands
        cards = birds // 2 + 1
        value = self.change(resources, hand=cards)
        after = resources.plus(hand=cards)
        if birds % 2 == 1 and resources.eggs > 0:  # may trade an egg in for one more
            trade = self.change(after, points=-1, hand=1, eggs=-1, free_nest_space=1)
            if trade > 0:
                value += trade
                after = after.plus(hand=1, eggs=-1, free_nest_space=1)
        return value + self.action_extras(Habitat.WETLANDS, after)

    def play_bird_value(self, bird: Bird, habitat: Habitat) -> float:
        birds_in_habitat = len(self.player_state.board.rows[habitat])
        effect = play_effect(self.player_state, bird, habitat, birds_in_habitat)
        value = self.change(self.resources, effect.points, **effect.changes)
        if self.use_abilities and bird.ability.ability_color() == AbilityColor.WHITE:
            after = self.resources.plus(**effect.changes)
            white = self.worth(ability_effect(bird.ability, Situation(self.view, after, bird, None, habitat)), after)[0]
            value += max(0.0, white)
        return value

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


class ValueBot(RandomBot):
    def __init__(self, name: str = "Value", model: PositionValueModel | None = None, use_abilities: bool = True):
        super().__init__(name)
        self.model = model if model is not None else PositionValueModel.from_file()
        self.use_abilities = use_abilities
        self._view_handle: ty.Callable[[Player], PlayerView] | None = None

    def set_game_view_handle(self, view_handle: ty.Callable[[Player], PlayerView]):
        self._view_handle = view_handle

    def view(self) -> PlayerView:
        assert self._view_handle is not None, "Must call set_game_view_handle before making decisions"
        return self._view_handle(self)

    def _decide_by_value(self, prompt: str, options: list):
        """The choice, or None if this isn't a decision the bot values"""
        if prompt == CHOOSE_ACTION:
            return self._position().choose_action(options)
        if prompt == CHOOSE_BIRD_TO_PLAY:
            return self._position().choose_bird_to_play(options)
        if prompt.startswith(CHOOSE_HABITAT_PREFIX):
            bird_name = prompt.removeprefix(CHOOSE_HABITAT_PREFIX).removesuffix(" in")
            return self._position().choose_habitat(bird_name, options)
        if prompt in (DISCARD_BIRD_FOR_FOOD, DISCARD_FOOD_FOR_EGG, DISCARD_EGG_FOR_CARD):
            return _yes_or_no(self._position().trade_in_is_worth_it(prompt))
        if self.use_abilities:
            if prompt.startswith(ACTIVATE_PREFIX) and prompt.endswith(ACTIVATE_SUFFIX):
                bird_name = prompt.removeprefix(ACTIVATE_PREFIX).removesuffix(ACTIVATE_SUFFIX)
                worth_it = self._position().activation_is_worth_it(bird_name)
                return None if worth_it is None else _yes_or_no(worth_it)
            if prompt.startswith(CACHE_PREFIX):
                return _yes_or_no(self._position().caching_is_worth_it())
        return None

    def _position(self) -> _Position:
        return _Position(self.model, self.view(), self.use_abilities)

    def decide(self, prompt, options):
        start = time.perf_counter()
        choice = self._decide_by_value(prompt, options)
        if choice is None:
            return super().decide(prompt, options)
        self._total_time += time.perf_counter() - start
        return choice


def _yes_or_no(answer: bool) -> BinaryAnswer:
    return BinaryAnswer.YES if answer else BinaryAnswer.NO
