import pytest
from support import ScriptedPlayer, force_rolls

from wingspan.food import Birdfeeder, Food, FoodDie, SumFoodCost, UnionFoodCost

W, S, FR, FI, M = Food.WORM, Food.SEED, Food.FRUIT, Food.FISH, Food.MOUSE


def feeder(*dice: FoodDie) -> Birdfeeder:
    birdfeeder = Birdfeeder()
    birdfeeder.dice = list(dice)
    return birdfeeder


# ---------------------------------------------------------------------------
# Dice
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "face, restriction, expected",
    [
        (FoodDie.FISH, None, True),
        (FoodDie.FISH, [Food.FISH], True),
        (FoodDie.FISH, [Food.WORM, Food.SEED], False),
        (FoodDie.WORM_OR_SEED, [Food.WORM], True),
        (FoodDie.WORM_OR_SEED, [Food.SEED], True),
        (FoodDie.WORM_OR_SEED, [Food.FISH, Food.MOUSE], False),
        (FoodDie.WORM, [Food.SEED], False),
    ],
)
def test_die_meets_restriction(face, restriction, expected):
    assert face.meets_restriction(restriction) is expected


def test_new_feeder_has_five_dice():
    assert len(Birdfeeder().dice) == 5


def test_can_reset_only_when_all_dice_match():
    assert feeder(FoodDie.SEED, FoodDie.SEED, FoodDie.SEED).can_reset()
    assert not feeder(FoodDie.SEED, FoodDie.SEED, FoodDie.FISH).can_reset()
    # Two different faces that both give worms are still different faces
    assert not feeder(FoodDie.WORM, FoodDie.WORM_OR_SEED).can_reset()


# ---------------------------------------------------------------------------
# Taking one die
# ---------------------------------------------------------------------------


def test_gain_food_takes_the_chosen_die():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.SEED, FoodDie.FISH)
    player = ScriptedPlayer("FISH")
    assert birdfeeder.gain_food(player) == Food.FISH
    assert sorted(d.name for d in birdfeeder.dice) == ["SEED", "WORM"]
    player.assert_script_used()


def test_gain_food_offers_each_face_once():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.WORM, FoodDie.SEED)
    player = ScriptedPlayer("WORM")
    birdfeeder.gain_food(player)
    assert sorted(player.log[0][1]) == ["SEED", "WORM"]


def test_gain_food_with_a_single_face_available_needs_no_decision():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.SEED)
    player = ScriptedPlayer()
    assert birdfeeder.gain_food(player, restriction=[Food.SEED]) == Food.SEED
    assert [d.name for d in birdfeeder.dice] == ["WORM"]


def test_gain_food_restriction_with_nothing_matching_returns_none_and_keeps_dice():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.SEED, FoodDie.FISH)
    assert birdfeeder.gain_food(ScriptedPlayer(), restriction=[Food.MOUSE]) is None
    assert len(birdfeeder.dice) == 3


def test_worm_or_seed_die_lets_player_choose_which_food():
    birdfeeder = feeder(FoodDie.WORM_OR_SEED, FoodDie.FISH)
    player = ScriptedPlayer("WORM_OR_SEED", "SEED")
    assert birdfeeder.gain_food(player) == Food.SEED
    assert sorted(player.log[1][1]) == ["SEED", "WORM"]


def test_worm_or_seed_die_with_restriction_only_offers_the_allowed_food():
    birdfeeder = feeder(FoodDie.WORM_OR_SEED, FoodDie.FISH)
    player = ScriptedPlayer()
    assert birdfeeder.gain_food(player, restriction=[Food.WORM]) == Food.WORM


def test_taking_the_last_die_rerolls_the_feeder(monkeypatch):
    birdfeeder = feeder(FoodDie.SEED)
    force_rolls(monkeypatch, *[FoodDie.FISH] * 5)
    # A single die always satisfies "all dice match", so the player is offered a reset as well
    player = ScriptedPlayer("NO")  # the lone die is then taken without further questions
    assert birdfeeder.gain_food(player) == Food.SEED
    assert len(birdfeeder.dice) == 5


def test_gain_food_can_reset_when_all_dice_match(monkeypatch):
    birdfeeder = feeder(*[FoodDie.SEED] * 5)
    force_rolls(monkeypatch, FoodDie.WORM, FoodDie.WORM, FoodDie.FISH, FoodDie.FISH, FoodDie.MOUSE)
    player = ScriptedPlayer("YES", "MOUSE")
    assert birdfeeder.gain_food(player) == Food.MOUSE
    assert player.log[0] == ("All dice show SEED. Reset the birdfeeder?", ["YES", "NO"])
    assert len(player.log) == 2
    assert len(birdfeeder.dice) == 4


def test_reset_is_not_offered_when_dice_differ():
    birdfeeder = feeder(FoodDie.SEED, FoodDie.SEED, FoodDie.FISH)
    player = ScriptedPlayer("SEED")
    birdfeeder.gain_food(player)
    assert player.prompts == ["Choose a food die from the birdfeeder"]


def test_gain_food_rerolls_automatically_when_all_dice_match_but_none_are_allowed(monkeypatch):
    birdfeeder = feeder(*[FoodDie.SEED] * 5)
    force_rolls(monkeypatch, FoodDie.FISH, FoodDie.WORM, FoodDie.WORM, FoodDie.WORM, FoodDie.WORM)
    assert birdfeeder.gain_food(ScriptedPlayer(), restriction=[Food.FISH]) == Food.FISH


# ---------------------------------------------------------------------------
# Taking all dice of one food
# ---------------------------------------------------------------------------


def test_gain_all_matching_takes_every_matching_die():
    birdfeeder = feeder(FoodDie.SEED, FoodDie.SEED, FoodDie.WORM, FoodDie.FISH, FoodDie.FRUIT)
    assert birdfeeder.gain_all_matching(ScriptedPlayer(), Food.SEED) == 2
    assert sorted(d.name for d in birdfeeder.dice) == ["FISH", "FRUIT", "WORM"]


def test_gain_all_matching_counts_the_worm_or_seed_die():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.WORM_OR_SEED, FoodDie.FISH, FoodDie.FRUIT, FoodDie.MOUSE)
    assert birdfeeder.gain_all_matching(ScriptedPlayer(), Food.SEED) == 1
    assert sorted(d.name for d in birdfeeder.dice) == ["FISH", "FRUIT", "MOUSE", "WORM"]


def test_gain_all_matching_with_nothing_to_take_gains_nothing():
    birdfeeder = feeder(FoodDie.WORM, FoodDie.FISH, FoodDie.FRUIT)
    assert birdfeeder.gain_all_matching(ScriptedPlayer(), Food.SEED) == 0
    assert len(birdfeeder.dice) == 3


def test_gain_all_matching_rerolls_when_feeder_runs_empty(monkeypatch):
    birdfeeder = feeder(FoodDie.SEED, FoodDie.SEED, FoodDie.SEED, FoodDie.SEED, FoodDie.WORM_OR_SEED)
    force_rolls(monkeypatch, *[FoodDie.FISH] * 5)
    # All dice match the food but they are not all the same face, so there is no reset offer
    assert birdfeeder.gain_all_matching(ScriptedPlayer(), Food.SEED) == 5
    assert len(birdfeeder.dice) == 5


def test_gain_all_matching_when_all_dice_match_can_keep_them(monkeypatch):
    birdfeeder = feeder(*[FoodDie.SEED] * 5)
    force_rolls(monkeypatch, *[FoodDie.FISH] * 5)
    player = ScriptedPlayer("NO")
    assert birdfeeder.gain_all_matching(player, Food.SEED) == 5
    assert len(birdfeeder.dice) == 5  # refilled because the feeder emptied
    player.assert_script_used()


def test_gain_all_matching_can_reset_and_then_take_the_new_dice(monkeypatch):
    birdfeeder = feeder(*[FoodDie.SEED] * 5)
    force_rolls(monkeypatch, FoodDie.SEED, FoodDie.SEED, FoodDie.FISH, FoodDie.FISH, FoodDie.WORM)
    player = ScriptedPlayer("YES")
    assert birdfeeder.gain_all_matching(player, Food.SEED) == 2
    assert sorted(d.name for d in birdfeeder.dice) == ["FISH", "FISH", "WORM"]
    assert len(player.log) == 1


def test_gain_all_matching_rerolls_for_free_when_all_dice_match_but_not_the_food(monkeypatch):
    birdfeeder = feeder(*[FoodDie.FISH] * 5)
    force_rolls(monkeypatch, FoodDie.SEED, FoodDie.SEED, FoodDie.SEED, FoodDie.WORM, FoodDie.MOUSE)
    player = ScriptedPlayer()
    assert birdfeeder.gain_all_matching(player, Food.SEED) == 3
    assert sorted(d.name for d in birdfeeder.dice) == ["MOUSE", "WORM"]


# ---------------------------------------------------------------------------
# Sum food costs
# ---------------------------------------------------------------------------


def test_sum_cost_description():
    assert SumFoodCost(W, S, "WILD").description() == "WORM+SEED+WILD"


@pytest.mark.parametrize(
    "cost, food, expected",
    [
        ((), [], True),
        ((W,), [W], True),
        ((W,), [], False),
        ((W, W), [W], False),
        ((W, W), [W, W], True),
        ((W, S), [S, W, FI], True),
        ((S, S, S), [S, S, S], True),
        ((S, S, S), [S, S], False),
        # Any two foods can stand in for one specific food
        ((FI,), [W, W], True),
        ((FI,), [W], False),
        ((FI, FI), [W, W, W], False),
        ((FI, FI), [W, W, W, W], True),
        ((FI, S), [S, W, W], True),
        ((FI, S), [W, W], False),
        # Wild accepts anything, and needs a real food
        (("WILD",), [M], True),
        (("WILD",), [], False),
        ((S, "WILD"), [S], False),
        ((S, "WILD"), [S, M], True),
        (("WILD", "WILD"), [W, S], True),
        # The specific food must not be spent on the wild
        ((S, "WILD"), [M, S], True),
        ((S, "WILD"), [S, S], True),
        # A missing specific food costs two foods, on top of one for the wild
        ((W, "WILD"), [S, S], False),
        ((W, "WILD"), [S, S, S], True),
        ((W, "WILD"), [W, S], True),
    ],
)
def test_sum_cost_can_pay(cost, food, expected):
    assert SumFoodCost(*cost).can_pay(food) is expected


def test_can_pay_does_not_spend_the_food():
    food = [W, S, S]
    SumFoodCost(S, S, "WILD").can_pay(food)
    assert food == [W, S, S]


def test_pay_removes_exactly_the_cost():
    food = [W, S, S, FI]
    SumFoodCost(S, W).pay(food, ScriptedPlayer())
    assert sorted(f.name for f in food) == ["FISH", "SEED"]


def test_free_bird_costs_nothing():
    food = [W, S]
    SumFoodCost().pay(food, ScriptedPlayer())
    assert food == [W, S]
    SumFoodCost().pay([], ScriptedPlayer())


def test_pay_wild_asks_which_food_to_spend():
    food = [S, W, FI]
    player = ScriptedPlayer("FISH")
    SumFoodCost(S, "WILD").pay(food, player)
    assert sorted(f.name for f in food) == ["WORM"]
    assert sorted(player.log[0][1]) == ["FISH", "WORM"]


def test_pay_wild_with_a_single_possible_choice_does_not_ask():
    food = [S, W]
    SumFoodCost(S, "WILD").pay(food, ScriptedPlayer())
    assert food == []


def test_pay_wild_with_identical_leftovers_does_not_ask():
    food = [S, W, W]
    SumFoodCost(S, "WILD").pay(food, ScriptedPlayer())  # decide_if_multiple sees one option
    assert food == [W]


def test_pay_with_two_foods_standing_in_for_one():
    food = [W, W, M]
    SumFoodCost(FI).pay(food, ScriptedPlayer("MOUSE", "WORM"))
    assert food == [W]


def test_pay_with_substitution_uses_both_when_only_two_foods():
    food = [W, S]
    SumFoodCost(FI).pay(food, ScriptedPlayer())
    assert food == []


def test_pay_with_substitution_keeps_matching_food_for_the_matched_part():
    food = [S, W, W, W]
    SumFoodCost(S, FI).pay(food, ScriptedPlayer("WORM", "WORM"))
    assert food == [W]


def test_pay_wild_then_substitution_each_choice_is_offered_from_what_is_left():
    food = [W, S, FR, FI]
    player = ScriptedPlayer("WORM", "SEED", "FRUIT")
    SumFoodCost("WILD", M).pay(food, player)
    assert food == [FI]
    assert sorted(player.log[0][1]) == ["FISH", "FRUIT", "SEED", "WORM"]
    assert sorted(player.log[1][1]) == ["FISH", "FRUIT", "SEED"]
    assert sorted(player.log[2][1]) == ["FISH", "FRUIT"]


# ---------------------------------------------------------------------------
# Union food costs
# ---------------------------------------------------------------------------


def test_union_cost_description():
    assert UnionFoodCost(S, FI).description() == "SEED/FISH"


@pytest.mark.parametrize(
    "food, expected",
    [
        ([], False),
        ([S], True),
        ([FI], True),
        ([W], False),
        ([W, W], True),
        ([W, M, FR], True),
    ],
)
def test_union_cost_can_pay(food, expected):
    assert UnionFoodCost(S, FI).can_pay(food) is expected


def test_union_pay_with_one_matching_type():
    food = [W, S]
    UnionFoodCost(S, FI).pay(food, ScriptedPlayer())
    assert food == [W]


def test_union_pay_chooses_between_matching_types():
    food = [S, FI, W]
    player = ScriptedPlayer("FISH")
    UnionFoodCost(S, FI).pay(food, player)
    assert sorted(f.name for f in food) == ["SEED", "WORM"]
    assert sorted(player.log[0][1]) == ["FISH", "SEED"]


def test_union_pay_prefers_one_matching_food_over_two_others():
    food = [S, W, W]
    UnionFoodCost(S, FI).pay(food, ScriptedPlayer())
    assert sorted(f.name for f in food) == ["WORM", "WORM"]


def test_union_pay_with_no_matching_food_spends_two_of_anything():
    food = [W, FR]
    UnionFoodCost(S, FI).pay(food, ScriptedPlayer())
    assert food == []


def test_union_pay_with_no_matching_food_and_spare_food_asks_for_two():
    food = [W, FR, M, M]
    player = ScriptedPlayer("MOUSE", "WORM")
    UnionFoodCost(S, FI).pay(food, player)
    assert sorted(f.name for f in food) == ["FRUIT", "MOUSE"]
    assert len(player.log) == 2


def test_union_pay_never_spends_food_the_player_does_not_have():
    for food in ([W, W], [W, FR, M], [S], [S, FI]):
        before = list(food)
        UnionFoodCost(S, FI).pay(food, ScriptedPlayer(default=lambda _p, options: options[0]))
        assert all(before.count(f) >= food.count(f) for f in set(before))
        assert len(food) < len(before)


def test_num_food_paid_matches_what_paying_actually_uses_for_every_core_bird():
    import random

    from wingspan.bots.random_bot import RandomBot
    from wingspan.expansions.core import BIRDS

    rng = random.Random(0)
    checked = 0
    for bird in BIRDS:
        for _ in range(30):
            food = [rng.choice(list(Food)) for _ in range(rng.randint(0, 6))]
            if not bird.food_cost.can_pay(food):
                continue
            expected = bird.food_cost.num_food_paid(food)
            before = len(food)
            bird.food_cost.pay(food, RandomBot())
            assert before - len(food) == expected, (bird.name, bird.food_cost.description())
            checked += 1
    assert checked > 1000
