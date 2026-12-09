import logging
import random
from dataclasses import dataclass

from wingspan.ability import Ability, AbilityColor, AbilityType, PinkAbility, Trigger
from wingspan.bird import Bird, Habitat, NestType
from wingspan.board import BirdState, PlayerState
from wingspan.food import Food, FoodDie
from wingspan.game import GameState

_LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Brown: eggs
# ---------------------------------------------------------------------------


class LayEggOnAnyBird(Ability):
    def description(self):
        return "WHEN ACTIVATED: Lay 1 egg on any bird."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return any(bs.eggs < bs.bird.nest_size for bs in player_state.board.all_birds())

    def activate(self, bird_state, player_state, game_state):
        player_state.board.lay_egg(player_state.player)


class LayEggOnThisBird(Ability):
    def description(self):
        return "WHEN ACTIVATED: Lay 1 egg on this bird."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return bird_state.eggs < bird_state.bird.nest_size

    def activate(self, bird_state, player_state, game_state):
        bird_state.eggs += 1
        _LOGGER.info(f"Laid an egg on {bird_state.bird.name}")


@dataclass
class AllPlayersLayOnNest(Ability):
    nest_type: NestType

    def description(self):
        nest = self.nest_type.name
        return (
            f"WHEN ACTIVATED: All players lay 1 egg on any 1 {nest} bird. "
            f"You may lay 1 egg on 1 additional {nest} bird."
        )

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return any(
            bs.bird.nest_type in [self.nest_type, NestType.STAR] and bs.eggs < bs.bird.nest_size
            for ps in game_state.player_states
            for bs in ps.board.all_birds()
        )

    def activate(self, bird_state, player_state, game_state):
        def matches(bs):
            return bs.bird.nest_type in [self.nest_type, NestType.STAR]

        first_bird = player_state.board.lay_egg(player_state.player, matches)

        other_players = game_state.player_order_starting_with(player_state)[1:]
        for ps in other_players:
            ps.board.lay_egg(ps.player, matches)

        # The extra egg has to go on a different bird from the first one.
        player_state.board.lay_egg(player_state.player, matches, lambda bs: bs is not first_bird)


# ---------------------------------------------------------------------------
# Brown: tucking (flocking)
# ---------------------------------------------------------------------------


class TuckAndDraw(Ability):
    def description(self):
        return "WHEN ACTIVATED: Tuck 1 bird from your hand behind this bird. If you do, draw one bird card."

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.birds_in_hand) > 0

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        player_state.tuck_from_hand(bird_state)
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))


@dataclass
class DiscardFoodTuckTwo(Ability):
    food: Food

    def description(self):
        return f"WHEN ACTIVATED: discard 1 {self.food.name} to tuck 2 birds from the deck behind this card."

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return self.food in player_state.food

    def activate(self, bird_state, player_state, game_state):
        player_state.food.remove(self.food)

        game_state.draw_bird_from_deck()
        game_state.draw_bird_from_deck()
        bird_state.tucked_cards += 2
        _LOGGER.info(f"{player_state.player.name()} tucked two cards behind {bird_state.bird.name}")


class TuckAndLayEggOnThis(Ability):
    def description(self):
        return "WHEN ACTIVATED: Tuck 1 card from your hand behind this bird. If you do, you may also lay 1 egg on this bird."

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.birds_in_hand) > 0

    def activate(self, bird_state, player_state, game_state):
        player_state.tuck_from_hand(bird_state)
        if bird_state.eggs < bird_state.bird.nest_size:
            bird_state.eggs += 1
            _LOGGER.info(f"Laid an egg on {bird_state.bird.name}")


class TuckAndLayEggOnAnyBird(Ability):
    def description(self):
        return "WHEN ACTIVATED: Tuck 1 card from your hand behind this bird. If you do, lay 1 egg on any bird."

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.birds_in_hand) > 0

    def activate(self, bird_state, player_state, game_state):
        player_state.tuck_from_hand(bird_state)
        player_state.board.lay_egg(player_state.player)


@dataclass
class TuckThenGain(Ability):
    foods: list[Food]  # gain one of these; a single entry means no choice

    def description(self):
        food_str = " or ".join(food.name for food in self.foods)
        return f"WHEN ACTIVATED: Tuck 1 card from your hand behind this bird. If you do, gain 1 {food_str} from the supply."

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.birds_in_hand) > 0

    def activate(self, bird_state, player_state, game_state):
        player_state.tuck_from_hand(bird_state)
        food = player_state.player.decide_if_multiple("Choose a food to gain from the supply", self.foods)
        _LOGGER.info(f"{player_state.player.name()} gains {food.name} from the supply")
        player_state.food.append(food)


# ---------------------------------------------------------------------------
# Brown: predators
# ---------------------------------------------------------------------------


@dataclass
class HuntForFood(Ability):
    food: Food

    def description(self):
        return (
            "WHEN ACTIVATED: Roll all dice not in birdfeeder. "
            f"If any are {self.food.name}, cache 1 {self.food.name} from the supply on this bird."
        )

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.HUNT

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(game_state.birdfeeder.dice) < 5  # with every die in the feeder there is nothing to roll

    def activate(self, bird_state, player_state, game_state):
        num_dice = 5 - len(game_state.birdfeeder.dice)
        rolls = [random.choice(list(FoodDie)) for _ in range(num_dice)]
        _LOGGER.info(f"Rolled {', '.join(roll.name for roll in rolls)}")

        if any(roll.meets_restriction([self.food]) for roll in rolls):
            _LOGGER.info(f"Hunt successful! Cached {self.food.name} on {bird_state.bird.name}")
            game_state.on_successful_hunt(game_state)
            bird_state.cached_food += 1
        else:
            _LOGGER.info("Hunt failed")


@dataclass
class HuntForBird(Ability):
    wingspan_limit: int  # strictly less than this tucks the card

    def description(self):
        return (
            "WHEN ACTIVATED: Look at a card from the deck. "
            f"If less than {self.wingspan_limit}cm, tuck it behind this bird. If not, discard it."
        )

    def ability_color(self):
        return AbilityColor.BROWN

    def ability_type(self):
        return AbilityType.HUNT

    def activate(self, bird_state, player_state, game_state):
        card = game_state.draw_bird_from_deck()
        if card.wingspan < self.wingspan_limit:
            _LOGGER.info(f"Hunt successful! Tucked {card.name} behind {bird_state.bird.name}")
            bird_state.tucked_cards += 1
            game_state.on_successful_hunt(game_state)
        else:
            game_state.discarded_birds.append(card)
            _LOGGER.info(f"Hunt failed, discarded {card.name}")


# ---------------------------------------------------------------------------
# Brown: food
# ---------------------------------------------------------------------------


@dataclass
class GainFoodIfAvailable(Ability):
    restriction: list[Food] | None
    option_to_cache: bool

    def description(self) -> str:
        food_str = "food" if self.restriction is None else "/".join(food.name for food in self.restriction)
        desc = f"WHEN ACTIVATED: Gain 1 {food_str} from the birdfeeder{'' if self.restriction is None else ', if available'}."
        if self.option_to_cache:
            desc += " You may cache it on this bird."
        return desc

    def ability_color(self) -> AbilityColor:
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return game_state.birdfeeder.can_gain(self.restriction)

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        food = game_state.birdfeeder.gain_food(player_state.player, restriction=self.restriction)
        if food is None:
            return

        if self.option_to_cache and player_state.player.decide_yes_no(f"Cache the gained {food.name}?"):
            bird_state.cached_food += 1
            _LOGGER.info(f"{food.name} cached on {bird_state.bird.name}")
        else:
            player_state.food.append(food)


@dataclass
class EatEggs(Ability):
    num_food_gained: int

    def description(self):
        return f"WHEN ACTIVATED: Discard one egg from any of your other birds to gain {self.num_food_gained} food from the supply."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return any(bs.eggs > 0 and bs is not bird_state for bs in player_state.board.all_birds())

    def activate(self, bird_state, player_state, game_state):
        player_state.board.discard_egg(player_state.player, lambda bs: bs != bird_state)
        for _ in range(self.num_food_gained):
            food = player_state.player.decide("Choose a food to gain from the supply", list(Food))
            _LOGGER.info(f"{player_state.player.name()} gains {food.name} from the supply")
            player_state.food.append(food)


class BirdfeederDraft(Ability):
    def description(self):
        return "WHEN ACTIVATED: Each player gains 1 food from the birdfeeder, starting with the player of your choice"

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        first_to_eat = player_state.player.decide("Choose which player goes first", game_state.player_states)
        eating_order = game_state.player_order_starting_with(first_to_eat)
        for ps in eating_order:
            ps.food.append(game_state.birdfeeder.gain_food(ps.player))


@dataclass
class CacheFromSupply(Ability):
    food: Food

    def description(self):
        return f"WHEN ACTIVATED: Cache 1 {self.food.name} from the supply on this bird."

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        bird_state.cached_food += 1
        _LOGGER.info(f"{self.food.name} cached on {bird_state.bird.name}")


@dataclass
class GainFromSupply(Ability):
    food: Food

    def description(self):
        return f"WHEN ACTIVATED: Gain 1 {self.food.name} from the supply."

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        player_state.food.append(self.food)


@dataclass
class AllPlayersGainFromSupply(Ability):
    food: Food

    def description(self):
        return f"WHEN ACTIVATED: All players gain 1 {self.food.name} from the supply."

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        for ps in game_state.player_states:
            _LOGGER.info(f"{ps.player.name()} gained {self.food.name} from the supply")
            ps.food.append(self.food)


class TradeFood(Ability):
    def description(self):
        return "WHEN ACTIVATED: Trade 1 food for any other type from the supply."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.food) > 0

    def activate(self, bird_state, player_state, game_state):
        give = player_state.player.decide_if_multiple("Choose a food to trade away", list(set(player_state.food)))
        player_state.food.remove(give)
        get = player_state.player.decide("Choose a food to gain", [f for f in Food if f != give])
        player_state.food.append(get)
        _LOGGER.info(f"{player_state.player.name()} trades {give.name} for {get.name}")


# ---------------------------------------------------------------------------
# Brown: cards
# ---------------------------------------------------------------------------


class AllPlayersDraw(Ability):
    def description(self):
        return "WHEN ACTIVATED: All players draw 1 card from the deck."

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        for ps in game_state.player_states:
            bird = game_state.draw_bird_from_deck()
            ps.player.receive_whisper(f"You drew {bird.name} from the deck")
            ps.birds_in_hand.append(bird)


class DrawOne(Ability):
    def description(self):
        return "WHEN ACTIVATED: Draw 1 card."

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))


class DiscardEggDrawTwo(Ability):
    def description(self):
        return "WHEN ACTIVATED: Discard 1 egg to draw 2 cards."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return player_state.board.num_eggs() > 0

    def activate(self, bird_state, player_state, game_state):
        player_state.board.discard_egg(player_state.player)
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))


@dataclass
class DrawThenDiscardAtEnd(Ability):
    num_drawn: int

    def description(self):
        return (
            f"WHEN ACTIVATED: Draw {self.num_drawn} card{'s' if self.num_drawn != 1 else ''}. "
            "If you do, discard 1 card from your hand at the end of your turn."
        )

    def ability_color(self):
        return AbilityColor.BROWN

    def activate(self, bird_state, player_state, game_state):
        for _ in range(self.num_drawn):
            player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))
        player_state.end_of_turn_discards += 1


# ---------------------------------------------------------------------------
# Brown: other
# ---------------------------------------------------------------------------


@dataclass
class BenefitForSmallest(Ability):
    habitat: Habitat

    def description(self) -> str:
        action_desc = {
            Habitat.FOREST: "gain 1 food from the birdfeeder",
            Habitat.WETLANDS: "draw 1 bird card",
        }[self.habitat]
        return f"WHEN ACTIVATED: Player(s) with the fewest birds in their {self.habitat.name} {action_desc}."

    def ability_color(self) -> AbilityColor:
        return AbilityColor.BROWN

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        ordered_players = game_state.player_order_starting_with(player_state)

        smallest = min(len(ps.board.rows[self.habitat]) for ps in ordered_players)
        players_with_fewest = [ps for ps in ordered_players if len(ps.board.rows[self.habitat]) == smallest]

        for ps in players_with_fewest:
            if self.habitat == Habitat.FOREST:
                ps.food.append(game_state.birdfeeder.gain_food(ps.player))
            elif self.habitat == Habitat.WETLANDS:
                ps.birds_in_hand.append(game_state.draw_bird(ps.player))
            else:
                raise NotImplementedError


class MoveIfRightmost(Ability):
    def description(self):
        return "WHEN ACTIVATED: If this bird is to the right of all other birds in its habitat, move it to another habitat."

    def ability_color(self):
        return AbilityColor.BROWN

    def helper(self, bird_state, player_state) -> tuple[Habitat, list[Habitat]]:
        habitat = player_state.board.habitat_of(bird_state)
        if player_state.board.rows[habitat][-1] is not bird_state:
            return habitat, []
        return habitat, [h for h in Habitat if h != habitat and len(player_state.board.rows[h]) < 5]

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        _current_habitat, options = self.helper(bird_state, player_state)
        return len(options) > 0

    def activate(self, bird_state, player_state, game_state):
        current_habitat, options = self.helper(bird_state, player_state)
        new_habitat = player_state.player.decide_if_multiple(f"Move {bird_state.bird.name} to which habitat?", options)
        player_state.board.rows[current_habitat].pop()
        player_state.board.rows[new_habitat].append(bird_state)
        _LOGGER.info(f"{bird_state.bird.name} moved to {new_habitat.name}")


@dataclass
class RepeatBrownPower(Ability):
    hunt_only: bool

    def description(self):
        if self.hunt_only:
            return "WHEN ACTIVATED: Repeat a HUNT power in this habitat."
        return "WHEN ACTIVATED: Repeat a brown power on another bird in this habitat."

    def ability_color(self):
        return AbilityColor.BROWN

    def can_repeat(self, ability: Ability) -> bool:
        return ability.ability_color() == AbilityColor.BROWN and (
            ability.ability_type() == AbilityType.HUNT if self.hunt_only else not isinstance(ability, RepeatBrownPower)
        )

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(self.repeatable_birds(bird_state, player_state, game_state)) > 0

    def repeatable_birds(
        self, bird_state: BirdState, player_state: PlayerState, game_state: GameState
    ) -> list[BirdState]:
        habitat = player_state.board.habitat_of(bird_state)
        return [
            bs
            for bs in player_state.board.rows[habitat]
            if self.can_repeat(bs.bird.ability) and bs.bird.ability.can_activate(bs, player_state, game_state)
        ]

    def activate(self, bird_state, player_state, game_state):
        candidates = self.repeatable_birds(bird_state, player_state, game_state)
        bird_to_repeat = player_state.player.decide_if_multiple("Choose a bird to repeat", candidates)
        _LOGGER.info(f"Repeating ability of {bird_to_repeat.bird.name}")
        bird_to_repeat.bird.ability.activate(bird_to_repeat, player_state, game_state)


# ---------------------------------------------------------------------------
# White: when played
# ---------------------------------------------------------------------------


@dataclass
class GainThreeFromSupply(Ability):
    food: Food

    def description(self):
        return f"WHEN PLAYED: Gain 3 {self.food.name} from the supply"

    def ability_color(self):
        return AbilityColor.WHITE

    def activate(self, bird_state, player_state, game_state):
        for _ in range(3):
            player_state.food.append(self.food)


class BirdCardDraft(Ability):
    def description(self):
        return (
            "WHEN PLAYED: Draw bird cards equal to the number of players +1. "
            "Starting with you and proceeding clockwise, "
            "each player selects 1 of those cards and places it into their hand. "
            "You keep the last card."
        )

    def ability_color(self):
        return AbilityColor.WHITE

    def activate(self, bird_state, player_state, game_state):
        draft_order = game_state.player_order_starting_with(player_state) + [player_state]
        available_birds = [game_state.draw_bird_from_deck() for _ in range(len(draft_order))]
        for ps in draft_order:
            ps.birds_in_hand.append(ps.player.decide_on_item_to_remove("Pick a bird to keep", available_birds))


class NoAbility(Ability):
    def description(self):
        return ""

    def ability_color(self):
        return AbilityColor.WHITE

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return False

    def activate(self, bird_state, player_state, game_state):
        pass


@dataclass
class LayOnTypedNests(Ability):
    nest_type: NestType

    def description(self):
        return f"WHEN PLAYED: Lay 1 egg on each of your birds with a {self.nest_type.name} nest"

    def ability_color(self):
        return AbilityColor.WHITE

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return any(
            bs.bird.nest_type in [self.nest_type, NestType.STAR] and bs.eggs < bs.bird.nest_size
            for bs in player_state.board.all_birds()
        )

    def activate(self, bird_state, player_state, game_state):
        for bs in player_state.board.all_birds():
            if bs.bird.nest_type in [self.nest_type, NestType.STAR] and bs.eggs < bs.bird.nest_size:
                _LOGGER.info(f"Laid an egg on {bs.bird.name}")
                bs.eggs += 1


class DrawTwoBonusKeepOne(Ability):
    def description(self):
        return "WHEN PLAYED: Draw 2 new bonus cards and keep 1."

    def ability_color(self):
        return AbilityColor.WHITE

    def activate(self, bird_state, player_state, game_state):
        bonus_cards = [game_state.draw_bonus_card_from_deck() for _ in range(2)]
        kept_card = player_state.player.decide_on_item_to_remove("Choose a bonus card to keep", bonus_cards)
        player_state.bonus_cards.append(kept_card)
        for card in bonus_cards:
            _LOGGER.info(f"{player_state.player.name()} discards {card.name}")
        game_state.discarded_bonus_cards.extend(bonus_cards)


class DrawTwo(Ability):
    def description(self):
        return "WHEN PLAYED: Draw 2 cards."

    def ability_color(self):
        return AbilityColor.WHITE

    def activate(self, bird_state, player_state, game_state):
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))
        player_state.birds_in_hand.append(game_state.draw_bird(player_state.player))


class PlayAdditionalBird(Ability):
    def description(self):
        return "WHEN PLAYED: Play an additional bird in this bird's habitat. Pay its normal cost."

    def ability_color(self):
        return AbilityColor.WHITE

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(self.playable_birds(player_state.board.habitat_of(bird_state), player_state)) > 0

    def playable_birds(self, habitat: Habitat, player_state: PlayerState) -> list[Bird]:
        if not player_state.board.can_play([habitat]):
            return []
        return [
            bird
            for bird in player_state.birds_in_hand
            if habitat in bird.habitats and bird.food_cost.can_pay(player_state.food)
        ]

    def activate(self, bird_state, player_state, game_state):
        habitat = player_state.board.habitat_of(bird_state)
        playable_birds = self.playable_birds(habitat, player_state)
        bird_to_play = player_state.player.decide_if_multiple("Choose a bird to play", playable_birds)
        player_state.play_bird(bird_to_play, game_state, force_habitat=habitat)


@dataclass
class GainAllFromFeeder(Ability):
    food: Food

    def description(self):
        return f"WHEN PLAYED: Gain all {self.food.name} that are in the birdfeeder."

    def ability_color(self):
        return AbilityColor.WHITE

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return game_state.birdfeeder.can_gain([self.food])

    def activate(self, bird_state, player_state, game_state):
        num_gained = game_state.birdfeeder.gain_all_matching(player_state.player, self.food)
        _LOGGER.info(f"{player_state.player.name()} gains {num_gained} {self.food}")
        player_state.food += [self.food] * num_gained


class DrawAllFromTray(Ability):
    def description(self):
        return "WHEN PLAYED: Draw the 3 face-up cards in the bird tray."

    def ability_color(self):
        return AbilityColor.WHITE

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(game_state.bird_tray) > 0

    def activate(self, bird_state, player_state, game_state):
        player_state.birds_in_hand.extend(game_state.bird_tray)
        game_state.bird_tray = []


# ---------------------------------------------------------------------------
# Pink: once between turns
# ---------------------------------------------------------------------------


@dataclass
class BroodParasite(PinkAbility):
    nest_type: NestType

    def description(self) -> str:
        return (
            "ONCE BETWEEN TURNS: When another player takes the 'lay eggs' action, "
            f"lay one egg on another bird with a {self.nest_type.name} nest."
        )

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return any(
            bs is not bird_state
            and bs.bird.nest_type in [self.nest_type, NestType.STAR]
            and bs.eggs < bs.bird.nest_size
            for bs in player_state.board.all_birds()
        )

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        player_state.board.lay_egg(
            player_state.player,
            lambda bs: bs.bird.nest_type in [self.nest_type, NestType.STAR],
            lambda bs: bs != bird_state,
        )

    def trigger(self, game_state: GameState) -> Trigger:
        return game_state.on_lay_eggs_action


class Scavenge(PinkAbility):
    def description(self):
        return "ONCE BETWEEN TURNS: When another player's predator succeeds, gain 1 die from the birdfeeder."

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        food = game_state.birdfeeder.gain_food(player_state.player)
        if food is not None:
            player_state.food.append(food)

    def trigger(self, game_state: GameState) -> Trigger:
        return game_state.on_successful_hunt


@dataclass
class OtherPlaysBirdGainFood(PinkAbility):
    habitat: Habitat
    food: Food

    def description(self):
        return (
            f"ONCE BETWEEN TURNS: When another player plays a bird in their {self.habitat.name}, "
            f"gain 1 {self.food.name} from the supply."
        )

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        player_state.food.append(self.food)

    def trigger(self, game_state: GameState) -> Trigger:
        return game_state.on_bird_played_in[self.habitat]


@dataclass
class OtherPlaysBirdTuck(PinkAbility):
    habitat: Habitat

    def description(self):
        return (
            f"ONCE BETWEEN TURNS: When another player plays a bird in their {self.habitat.name}, "
            "tuck 1 card from your hand behind this bird."
        )

    def ability_type(self):
        return AbilityType.FLOCK

    def can_activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState) -> bool:
        return len(player_state.birds_in_hand) > 0

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        player_state.tuck_from_hand(bird_state)

    def trigger(self, game_state: GameState) -> Trigger:
        return game_state.on_bird_played_in[self.habitat]


@dataclass
class OtherGainsFoodCache(PinkAbility):
    food: Food

    def description(self):
        return (
            "ONCE BETWEEN TURNS: When another player takes the 'gain food' action, "
            f"if they gain any number of {self.food.name}, cache 1 {self.food.name} from the supply on this bird."
        )

    def activate(self, bird_state: BirdState, player_state: PlayerState, game_state: GameState):
        bird_state.cached_food += 1
        _LOGGER.info(f"{self.food.name} cached on {bird_state.bird.name}")

    def trigger(self, game_state: GameState) -> Trigger:
        return game_state.on_food_gained_from_action[self.food]
