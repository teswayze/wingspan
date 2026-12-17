"""What bird powers are worth to the value bot, in the model's own terms."""

import pytest
from support import egg_sink, fill_row, hand, make_bird, make_game, place
from test_value_bot import model_valuing

from wingspan.bird import Habitat, NestType
from wingspan.board import Action as Action_
from wingspan.bots.ability_value import Effect, Situation, ability_effect, hunt_chance
from wingspan.bots.random_bot import RandomBot
from wingspan.bots.value_bot import ValueBot
from wingspan.expansions import core
from wingspan.expansions.core import abilities
from wingspan.food import Food, FoodDie, SumFoodCost
from wingspan.player import BinaryAnswer
from wingspan.position_value.features import Resources


def setup():
    bot = ValueBot(model=model_valuing(food=2, hand=2, eggs=1))
    game, (player_state,) = make_game(bot)
    bot.set_game_view_handle(game.view_from_perspective)
    return bot, game, player_state


def effect_of(ability, player_state, game, *, bird_state=None, habitat=Habitat.WETLANDS) -> Effect:
    bot = player_state.player
    view = game.view_from_perspective(bot)
    bird = bird_state.bird if bird_state else make_bird(habitats=[habitat], ability=ability)
    return ability_effect(ability, Situation(view, Resources.of(player_state), bird, bird_state, habitat))


def test_a_food_power_is_one_food_if_the_feeder_has_one_and_nothing_otherwise():
    _, game, player_state = setup()
    power = abilities.GainFoodIfAvailable([Food.FISH], option_to_cache=False)
    assert effect_of(power, player_state, game).changes == {"food": 1}
    game.birdfeeder.dice = [FoodDie.WORM, FoodDie.SEED, FoodDie.WORM, FoodDie.SEED, FoodDie.MOUSE]
    assert effect_of(power, player_state, game) == Effect()


def test_laying_a_power_egg_is_a_point_and_needs_room():
    _, game, player_state = setup()
    power = abilities.LayEggOnAnyBird()
    assert effect_of(power, player_state, game) == Effect()
    egg_sink(player_state)
    effect = effect_of(power, player_state, game)
    assert effect.points == 1 and effect.changes == {"eggs": 1, "free_nest_space": -1}


def test_tucking_scores_a_point_and_costs_the_card():
    _, game, player_state = setup()
    power = abilities.TuckAndDraw()
    assert effect_of(power, player_state, game) == Effect()
    hand(player_state, "A")
    assert effect_of(power, player_state, game) == Effect(points=1)
    assert effect_of(abilities.TuckThenGain([Food.SEED]), player_state, game).changes == {"hand": -1, "food": 1}


def test_a_hunt_is_worth_its_chance_of_success():
    assert hunt_chance(Food.FISH, dice_in_feeder=5) == 0
    assert hunt_chance(Food.FISH, dice_in_feeder=4) == pytest.approx(1 / 6)
    assert hunt_chance(Food.SEED, dice_in_feeder=4) == pytest.approx(2 / 6)  # the worm-or-seed face counts
    _, game, player_state = setup()
    game.birdfeeder.dice = game.birdfeeder.dice[:3]
    assert effect_of(abilities.HuntForFood(Food.FISH), player_state, game).points == pytest.approx(1 - (5 / 6) ** 2)


def test_a_power_that_helps_everyone_is_worth_only_what_it_gives_you_over_the_opponents():
    _, game, player_state = setup()
    effect = effect_of(abilities.AllPlayersDraw(), player_state, game)
    assert effect.changes == effect.rival_changes == {"hand": 1}
    draft = effect_of(abilities.BirdCardDraft(), player_state, game)
    assert draft.changes == {"hand": 2} and draft.rival_changes == {"hand": 1}


def test_the_smallest_row_power_helps_only_whoever_has_the_fewest_birds():
    bot = ValueBot(model=model_valuing())
    other = RandomBot("Other")
    game, (player_state, other_state) = make_game(bot, other)
    bot.set_game_view_handle(game.view_from_perspective)
    power = abilities.BenefitForSmallest(Habitat.FOREST)
    assert effect_of(power, player_state, game).changes == {"food": 1}  # tied, so both gain
    assert effect_of(power, player_state, game).rival_changes == {"food": 1}
    fill_row(other_state, Habitat.FOREST, 1)
    alone = effect_of(power, player_state, game)
    assert alone.changes == {"food": 1} and alone.rival_changes == {}
    fill_row(player_state, Habitat.FOREST, 2)
    assert effect_of(power, player_state, game).changes == {}


def test_activation_follows_what_the_model_values():
    bot, game, player_state = setup()
    place(
        player_state,
        Habitat.WETLANDS,
        make_bird("Gainer", habitats=[Habitat.WETLANDS], ability=abilities.GainFromSupply(Food.SEED)),
    )
    place(
        player_state, Habitat.WETLANDS, make_bird("Trader", habitats=[Habitat.WETLANDS], ability=abilities.TradeFood())
    )
    assert bot.decide("Activate Gainer ability?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.YES
    assert bot.decide("Activate Trader ability?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO
    unvalued = ValueBot(model=model_valuing())
    game, (player_state,) = make_game(unvalued)
    unvalued.set_game_view_handle(game.view_from_perspective)
    place(
        player_state,
        Habitat.WETLANDS,
        make_bird("Gainer", habitats=[Habitat.WETLANDS], ability=abilities.GainFromSupply(Food.SEED)),
    )
    assert unvalued.decide("Activate Gainer ability?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO


def test_a_costly_power_is_declined_when_the_cost_is_worth_more_than_the_prize():
    bot = ValueBot(model=model_valuing(food=5))
    game, (player_state,) = make_game(bot)
    bot.set_game_view_handle(game.view_from_perspective)
    place(player_state, Habitat.FOREST, make_bird("Tucker", ability=abilities.DiscardFoodTuckTwo(Food.SEED)))
    player_state.food.append(Food.SEED)
    assert bot.decide("Activate Tucker ability?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO  # -5 for +2
    player_state.food.clear()
    assert bot.decide("Activate Tucker ability?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO


def test_a_habitat_with_a_good_brown_power_beats_one_without():
    bot = ValueBot(model=model_valuing(hand=1))
    game, (player_state,) = make_game(bot)
    bot.set_game_view_handle(game.view_from_perspective)
    place(player_state, Habitat.FOREST, make_bird(habitats=[Habitat.FOREST], ability=abilities.DrawOne()))
    place(player_state, Habitat.FOREST, make_bird(habitats=[Habitat.FOREST]))
    place(player_state, Habitat.WETLANDS, make_bird(habitats=[Habitat.WETLANDS]))
    # Wetlands: 1 bird draws 1 card. Forest: 2 birds gain 2 food (worthless here) but the forest power draws a card
    assert bot.decide("Choose an action", [Action_.GAIN_FOOD, Action_.DRAW_BIRD_CARDS]) in (
        Action_.GAIN_FOOD,
        Action_.DRAW_BIRD_CARDS,
    )
    position = bot._position()
    assert position.gain_food_value() == pytest.approx(
        position.row_value(Habitat.FOREST, position.resources.plus(food=2))
    )
    assert position.gain_food_value() > 0


def test_it_picks_the_bird_whose_when_played_power_adds_the_most():
    bot = ValueBot(model=model_valuing(hand=4))
    game, (player_state,) = make_game(bot)
    bot.set_game_view_handle(game.view_from_perspective)
    plain = make_bird("Plain", points=1)
    drawer = make_bird("Drawer", points=1, ability=abilities.DrawTwo())
    hand(player_state, plain, drawer)
    assert bot.decide("Choose a bird to play", [plain, drawer]) is drawer
    off = ValueBot(model=model_valuing(hand=4), use_abilities=False)
    off.set_game_view_handle(game.view_from_perspective)
    player_state.player = off
    values = {bird.name: off._position().play_bird_value(bird, Habitat.FOREST) for bird in (plain, drawer)}
    assert values["Plain"] == values["Drawer"]


def test_a_second_bird_can_be_played_with_the_additional_bird_power():
    _, game, player_state = setup()
    egg_sink(player_state, eggs=1)  # the second bird in the habitat costs an egg
    power = abilities.PlayAdditionalBird()
    assert effect_of(power, player_state, game, habitat=Habitat.FOREST).alternatives == []
    hand(player_state, make_bird("Cheap", habitats=[Habitat.FOREST], cost=SumFoodCost()))
    options = effect_of(power, player_state, game, habitat=Habitat.FOREST).alternatives
    assert len(options) == 1 and options[0].changes["hand"] == -1


def test_a_repeat_power_is_worth_the_best_power_it_could_repeat():
    _, game, player_state = setup()
    place(player_state, Habitat.FOREST, make_bird(habitats=[Habitat.FOREST], ability=abilities.DrawOne()))
    repeater = place(
        player_state,
        Habitat.FOREST,
        make_bird("R", habitats=[Habitat.FOREST], ability=abilities.RepeatBrownPower(False)),
    )
    effect = effect_of(repeater.bird.ability, player_state, game, bird_state=repeater, habitat=Habitat.FOREST)
    assert [alternative.changes for alternative in effect.alternatives] == [{"hand": 1}]


def test_a_rightmost_bird_can_move_and_others_cannot():
    _, game, player_state = setup()
    first = place(
        player_state, Habitat.FOREST, make_bird(habitats=[Habitat.FOREST], ability=abilities.MoveIfRightmost())
    )
    last = place(
        player_state, Habitat.FOREST, make_bird(habitats=[Habitat.FOREST], ability=abilities.MoveIfRightmost())
    )
    assert (
        effect_of(first.bird.ability, player_state, game, bird_state=first, habitat=Habitat.FOREST).alternatives == []
    )
    moves = effect_of(last.bird.ability, player_state, game, bird_state=last, habitat=Habitat.FOREST).alternatives
    assert sorted(tuple(move.changes) for move in moves) == [
        ("birds_forest", "birds_grassland"),
        ("birds_forest", "birds_wetlands"),
    ]


def test_caching_is_chosen_when_a_point_beats_a_food():
    cheap_food = ValueBot(model=model_valuing(food=0.1))
    game, _ = make_game(cheap_food)
    cheap_food.set_game_view_handle(game.view_from_perspective)
    assert cheap_food.decide("Cache the gained SEED?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.YES
    dear_food = ValueBot(model=model_valuing(food=3))
    game, _ = make_game(dear_food)
    dear_food.set_game_view_handle(game.view_from_perspective)
    assert dear_food.decide("Cache the gained SEED?", [BinaryAnswer.YES, BinaryAnswer.NO]) == BinaryAnswer.NO


# Every power on a core bird, put somewhere it can do something, must be recognised (apart from those with no effect)
NO_EFFECT = (abilities.NoAbility, abilities.TradeFood)


def test_every_power_in_the_core_set_is_valued():
    bot, game, player_state = setup()
    bot.model = model_valuing()
    egg_sink(player_state, Habitat.FOREST, eggs=2)
    egg_sink(player_state, Habitat.GRASSLAND, eggs=2)
    player_state.food.extend([Food.SEED, Food.FISH, Food.WORM, Food.FRUIT, Food.MOUSE])
    hand(player_state, make_bird(habitats=list(Habitat)), make_bird(habitats=list(Habitat)))
    for nest in NestType:
        place(player_state, Habitat.GRASSLAND, make_bird(habitats=[Habitat.GRASSLAND], nest=nest))
    helper = place(player_state, Habitat.WETLANDS, make_bird(habitats=[Habitat.WETLANDS], ability=abilities.DrawOne()))
    game.birdfeeder.dice = game.birdfeeder.dice[:3]
    seen = set()
    for bird in core.BIRDS:
        kind = type(bird.ability)
        if kind in seen or kind in NO_EFFECT:
            continue
        seen.add(kind)
        bird_state = place(
            player_state,
            Habitat.WETLANDS,
            make_bird(f"X-{kind.__name__}", habitats=[Habitat.WETLANDS], ability=bird.ability),
        )
        effect = effect_of(bird.ability, player_state, game, bird_state=bird_state, habitat=Habitat.WETLANDS)
        player_state.board.rows[Habitat.WETLANDS].remove(bird_state)
        assert effect != Effect(), f"{kind.__name__} is valued at nothing"
    assert helper
    assert len(seen) > 20


def test_a_power_that_feeds_everyone_is_used_only_by_whoever_has_less():
    bot = ValueBot(model=model_valuing(**{"sqrt(food)": 3}))  # each extra food is worth less than the last
    rival = RandomBot("Rival")
    game, (player_state, rival_state) = make_game(bot, rival)
    bot.set_game_view_handle(game.view_from_perspective)
    place(
        player_state,
        Habitat.WETLANDS,
        make_bird("Sharer", habitats=[Habitat.WETLANDS], ability=abilities.AllPlayersGainFromSupply(Food.SEED)),
    )
    prompt, answers = "Activate Sharer ability?", [BinaryAnswer.YES, BinaryAnswer.NO]

    player_state.food[:] = [Food.SEED]
    rival_state.food[:] = [Food.SEED] * 4
    assert bot.decide(prompt, answers) == BinaryAnswer.YES  # one food becomes two; four becomes five
    player_state.food[:] = [Food.SEED] * 4
    rival_state.food[:] = [Food.SEED]
    assert bot.decide(prompt, answers) == BinaryAnswer.NO
    rival_state.food[:] = [Food.SEED] * 4
    assert bot.decide(prompt, answers) == BinaryAnswer.NO  # level: nothing gained over them


def test_the_egg_everyone_lays_only_counts_for_an_opponent_with_room():
    bot = ValueBot(model=model_valuing())
    rival = RandomBot("Rival")
    game, (player_state, rival_state) = make_game(bot, rival)
    bot.set_game_view_handle(game.view_from_perspective)
    egg_sink(player_state)
    power = abilities.AllPlayersLayOnNest(NestType.BOWL)
    with_rival_room = egg_sink(rival_state)
    assert effect_of(power, player_state, game).rival_changes == {"eggs": 1, "free_nest_space": -1}
    with_rival_room.eggs = with_rival_room.bird.nest_size
    assert effect_of(power, player_state, game).rival_changes == {}
    assert bot._position().worth(effect_of(power, player_state, game), Resources.of(player_state))[0] > 0
