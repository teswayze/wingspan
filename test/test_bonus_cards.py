import random
import re
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from support import FakeBonus, ScriptedPlayer, hand, make_bird

from wingspan.bird import Bird, Habitat, NestType
from wingspan.board import BirdState, PlayerState
from wingspan.bonus import BonusCard, CountBonusCard, TieredBonusCard
from wingspan.expansions.core import BIRDS, BONUS_CARDS, abilities
from wingspan.food import Food, SumFoodCost, UnionFoodCost

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS
ROWS = [F, G, WET]
CARDS = {card.name: card for card in BONUS_CARDS}


def new_player() -> PlayerState:
    return PlayerState(player=ScriptedPlayer(), food=[], birds_in_hand=[], bonus_cards=[])


def board_with(*entries: Bird | tuple[Bird, dict]) -> PlayerState:
    """Put birds on a board, each in the first habitat it lives in (spilling into other rows once a row has 5)."""
    state = new_player()
    for entry in entries:
        bird, kwargs = entry if isinstance(entry, tuple) else (entry, {})
        rows = list(bird.habitats) + [h for h in ROWS if h not in bird.habitats]
        row = next(h for h in rows if len(state.board.rows[h]) < 5)
        state.board.rows[row].append(BirdState(bird=bird, **kwargs))
    return state


def named(name: str, **kwargs) -> Bird:
    return make_bird(name, **kwargs)


# ---------------------------------------------------------------------------
# Every tiered / per-bird card agrees with its own description at every count
# ---------------------------------------------------------------------------


def table_from_description(description: str) -> Callable[[int], int]:
    """Read the scoring tiers out of the card text, e.g. '2 to 3 birds: 3 points\\n4+ birds: 7 points'."""
    tiers: list[tuple[int, int, int]] = []  # (low, high, points)
    per_bird = None
    for line in description.splitlines()[1:]:
        if m := re.fullmatch(r"(\d+) to (\d+) birds: (\d+) points?", line):
            tiers.append((int(m[1]), int(m[2]), int(m[3])))
        elif m := re.fullmatch(r"(\d+)\+ birds: (\d+) points?", line):
            tiers.append((int(m[1]), 10**6, int(m[2])))
        elif m := re.fullmatch(r"(\d+) birds: (\d+) points?", line):
            tiers.append((int(m[1]), int(m[1]), int(m[2])))
        elif m := re.fullmatch(r"(\d+) points? per bird", line):
            per_bird = int(m[1])
        else:
            raise AssertionError(f"Unparseable scoring line: {line!r}")

    def points(count: int) -> int:
        if per_bird is not None:
            return per_bird * count
        return next((pts for low, high, pts in tiers if low <= count <= high), 0)

    return points


@dataclass
class Spec:
    card: BonusCard
    good: Callable[[int], Bird | tuple[Bird, dict]]  # the i-th bird that counts
    bad: Callable[[int], Bird | tuple[Bird, dict]]  # the i-th bird that does not
    max_count: int = 12
    in_hand: bool = False  # cards counted in hand rather than on the board


def cost(*items, kind=SumFoodCost):
    return kind(*items)


SPECS = [
    Spec(CARDS["ANATOMIST"], lambda i: named("CANVASBACK"), lambda i: named("TRUMPETER SWAN")),
    Spec(CARDS["CARTOGRAPHER"], lambda i: named("EASTERN BLUEBIRD"), lambda i: named("MALLARD")),
    Spec(CARDS["PHOTOGRAPHER"], lambda i: named("BLUE JAY"), lambda i: named("MALLARD")),
    Spec(CARDS["HISTORIAN"], lambda i: named("COOPER'S HAWK"), lambda i: named("BARN OWL")),
    Spec(CARDS["BACKYARD BIRDER"], lambda i: make_bird(points=3), lambda i: make_bird(points=4)),
    Spec(CARDS["LARGE BIRD SPECIALIST"], lambda i: make_bird(wingspan=66), lambda i: make_bird(wingspan=65)),
    Spec(CARDS["PASSERINE SPECIALIST"], lambda i: make_bird(wingspan=30), lambda i: make_bird(wingspan=31)),
    Spec(CARDS["FORESTER"], lambda i: make_bird(habitats=[F]), lambda i: make_bird(habitats=[F, G]), max_count=5),
    Spec(
        CARDS["PRAIRIE MANAGER"], lambda i: make_bird(habitats=[G]), lambda i: make_bird(habitats=[G, WET]), max_count=5
    ),
    Spec(
        CARDS["WETLAND SCIENTIST"],
        lambda i: make_bird(habitats=[WET]),
        lambda i: make_bird(habitats=[F, WET]),
        max_count=5,
    ),
    Spec(
        CARDS["BIRD FEEDER"],
        lambda i: make_bird(cost=cost(Food.SEED, Food.WORM)),
        lambda i: make_bird(cost=cost(Food.WORM)),
    ),
    Spec(
        CARDS["FISHERY MANAGER"], lambda i: make_bird(cost=cost(Food.FISH)), lambda i: make_bird(cost=cost(Food.MOUSE))
    ),
    Spec(
        CARDS["VITICULTURALIST"],
        lambda i: make_bird(cost=cost(Food.FRUIT, Food.FRUIT)),
        lambda i: make_bird(cost=cost(Food.SEED)),
    ),
    Spec(CARDS["RODENTOLOGIST"], lambda i: make_bird(cost=cost(Food.MOUSE)), lambda i: make_bird(cost=cost(Food.FISH))),
    Spec(
        CARDS["OMNIVORE EXPERT"],
        lambda i: make_bird(cost=cost(Food.SEED, "WILD")),
        lambda i: make_bird(cost=cost(Food.SEED)),
    ),
    Spec(
        CARDS["FOOD WEB EXPERT"],
        lambda i: make_bird(cost=cost(Food.WORM, Food.WORM)),
        lambda i: make_bird(cost=cost(Food.WORM, Food.SEED)),
    ),
    Spec(
        CARDS["ENCLOSURE BUILDER"], lambda i: make_bird(nest=NestType.GROUND), lambda i: make_bird(nest=NestType.BOWL)
    ),
    Spec(CARDS["NEST BOX BUILDER"], lambda i: make_bird(nest=NestType.CAVITY), lambda i: make_bird(nest=NestType.BOWL)),
    Spec(
        CARDS["PLATFORM BUILDER"], lambda i: make_bird(nest=NestType.PLATFORM), lambda i: make_bird(nest=NestType.BOWL)
    ),
    Spec(
        CARDS["WILDLIFE GARDENER"], lambda i: make_bird(nest=NestType.BOWL), lambda i: make_bird(nest=NestType.CAVITY)
    ),
    Spec(
        CARDS["BIRD COUNTER"],
        lambda i: make_bird(ability=abilities.TuckAndDraw()),
        lambda i: make_bird(ability=abilities.LayEggOnAnyBird()),
    ),
    Spec(
        CARDS["FALCONER"],
        lambda i: make_bird(ability=abilities.HuntForFood(Food.FISH)),
        lambda i: make_bird(ability=abilities.LayEggOnAnyBird()),
    ),
    Spec(
        CARDS["BREEDING MANAGER"],
        lambda i: (make_bird(nest_size=6), {"eggs": 4}),
        lambda i: (make_bird(nest_size=6), {"eggs": 3}),
    ),
    Spec(CARDS["OOLOGIST"], lambda i: (make_bird(), {"eggs": 1}), lambda i: (make_bird(), {"eggs": 0})),
    Spec(CARDS["VISIONARY LEADER"], lambda i: make_bird(), lambda i: make_bird(), max_count=12, in_hand=True),
]


def state_for(spec: Spec, count: int) -> PlayerState:
    if spec.in_hand:
        state = new_player()
        hand(state, *[bird for bird in (spec.good(i) for i in range(count)) if isinstance(bird, Bird)])
        return state
    return board_with(*[spec.good(i) for i in range(count)], *[spec.bad(i) for i in range(3)])


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.card.name)
def test_score_follows_the_cards_own_description_at_every_count(spec):
    card = spec.card
    expected = table_from_description(card.description())
    for count in range(spec.max_count + 1):
        assert card.score(state_for(spec, count)) == expected(count), f"{card.name} with {count} qualifying birds"


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.card.name)
def test_non_qualifying_birds_alone_score_nothing(spec):
    if not spec.in_hand:
        assert spec.card.score(board_with(*[spec.bad(i) for i in range(5)])) == 0


def test_every_core_bonus_card_is_covered_by_a_spec_or_its_own_tests():
    # Ecologist scores from row sizes rather than a count of qualifying birds, so it has dedicated tests below
    assert set(CARDS) == {spec.card.name for spec in SPECS} | {"ECOLOGIST"}


# ---------------------------------------------------------------------------
# Spot checks of exact thresholds (written from the card text rather than derived from the code)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "card, count, points",
    [
        (CARDS["ANATOMIST"], 1, 0),
        (CARDS["ANATOMIST"], 2, 3),
        (CARDS["ANATOMIST"], 3, 3),
        (CARDS["ANATOMIST"], 4, 7),
        (CARDS["ANATOMIST"], 6, 7),
        (CARDS["PHOTOGRAPHER"], 3, 0),
        (CARDS["PHOTOGRAPHER"], 4, 3),
        (CARDS["PHOTOGRAPHER"], 5, 3),
        (CARDS["PHOTOGRAPHER"], 6, 6),
        (CARDS["PHOTOGRAPHER"], 9, 6),
        (CARDS["BACKYARD BIRDER"], 4, 0),
        (CARDS["BACKYARD BIRDER"], 5, 3),
        (CARDS["BACKYARD BIRDER"], 6, 3),
        (CARDS["BACKYARD BIRDER"], 7, 6),
        (CARDS["FORESTER"], 2, 0),
        (CARDS["FORESTER"], 3, 4),
        (CARDS["FORESTER"], 4, 4),
        (CARDS["FORESTER"], 5, 8),
        (CARDS["PRAIRIE MANAGER"], 1, 0),
        (CARDS["PRAIRIE MANAGER"], 2, 3),
        (CARDS["PRAIRIE MANAGER"], 3, 3),
        (CARDS["PRAIRIE MANAGER"], 4, 8),
        (CARDS["WETLAND SCIENTIST"], 2, 0),
        (CARDS["WETLAND SCIENTIST"], 3, 3),
        (CARDS["WETLAND SCIENTIST"], 4, 3),
        (CARDS["WETLAND SCIENTIST"], 5, 7),
        (CARDS["OOLOGIST"], 6, 0),
        (CARDS["OOLOGIST"], 7, 3),
        (CARDS["OOLOGIST"], 8, 3),
        (CARDS["OOLOGIST"], 9, 6),
        (CARDS["VISIONARY LEADER"], 4, 0),
        (CARDS["VISIONARY LEADER"], 5, 4),
        (CARDS["VISIONARY LEADER"], 7, 4),
        (CARDS["VISIONARY LEADER"], 8, 7),
    ],
)
def test_known_thresholds(card, count, points):
    spec = next(s for s in SPECS if s.card is card)
    assert card.score(state_for(spec, count)) == points


# ---------------------------------------------------------------------------
# Name matching
# ---------------------------------------------------------------------------


def score_of_n_birds_named(card, name: str, n: int) -> int:
    return card.score(board_with(*[named(name) for _ in range(n)]))


@pytest.mark.parametrize(
    "name, counts",
    [
        ("CANVASBACK", True),  # ends in BACK
        ("TUFTED TITMOUSE", False),  # TUFT is not in the official body-part appendix
        ("RED-HEADED WOODPECKER", True),  # HEADED
        ("RED-WINGED BLACKBIRD", True),
        ("BLACK-BILLED MAGPIE", True),
        ("RUBY-THROATED HUMMINGBIRD", True),
        ("CEDAR WAXWING", True),
        ("BLACK-CROWNED NIGHT-HERON", True),
        ("RED CROSSBILL", True),
        ("SCISSOR-TAILED FLYCATCHER", True),
        ("TRUMPETER SWAN", False),  # RUMP only occurs in the middle of the word
        ("CAPE MAY WARBLER", False),  # CAP is only the start of CAPE
        ("MALLARD", False),
        ("BALD EAGLE", False),
        ("BARN OWL", False),
        ("KILLDEER", False),
    ],
)
def test_anatomist_counts_body_parts_in_names(name, counts):
    assert score_of_n_birds_named(CARDS["ANATOMIST"], name, 2) == (3 if counts else 0)


@pytest.mark.parametrize(
    "name, counts",
    [
        ("AMERICAN COOT", True),
        ("EASTERN BLUEBIRD", True),
        ("NORTHERN CARDINAL", True),
        ("CAROLINA CHICKADEE", True),
        ("WESTERN MEADOWLARK", True),
        ("MOUNTAIN BLUEBIRD", True),
        ("CANADA GOOSE", True),
        ("BALD EAGLE", False),
        ("BARN OWL", False),
    ],
)
def test_cartographer_counts_geography_words(name, counts):
    assert score_of_n_birds_named(CARDS["CARTOGRAPHER"], name, 2) == (3 if counts else 0)


@pytest.mark.parametrize(
    "name, counts",
    [
        ("BLUE JAY", True),
        ("GREEN HERON", True),
        ("AMERICAN GOLDFINCH", True),  # GOLD is a prefix of GOLDFINCH
        ("ROSE-BREASTED GROSBEAK", True),
        ("RED-WINGED BLACKBIRD", True),
        ("YELLOW-RUMPED WARBLER", True),
        ("BARRED OWL", False),  # RED inside BARRED is not a colour
        ("BELTED KINGFISHER", False),
        ("MALLARD", False),
    ],
)
def test_photographer_counts_colour_words(name, counts):
    assert score_of_n_birds_named(CARDS["PHOTOGRAPHER"], name, 4) == (3 if counts else 0)


@pytest.mark.parametrize(
    "name, counts",
    [
        ("COOPER'S HAWK", True),
        ("STELLER’S JAY", True),  # curly apostrophe
        ("WILSON'S SNIPE", True),
        ("BARN OWL", False),
        ("MALLARD", False),
    ],
)
def test_historian_counts_possessive_names(name, counts):
    assert score_of_n_birds_named(CARDS["HISTORIAN"], name, 1) == (2 if counts else 0)


def test_a_bird_counts_once_even_with_several_matching_words():
    # RED-HEADED WOODPECKER has both a colour and a body part, and a bird scores once per card
    assert score_of_n_birds_named(CARDS["ANATOMIST"], "RED-HEADED WOODPECKER", 2) == 3
    assert score_of_n_birds_named(CARDS["PHOTOGRAPHER"], "RED-HEADED WOODPECKER", 4) == 3


# ---------------------------------------------------------------------------
# Rules that need more than a count
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nest, card",
    [
        (NestType.GROUND, CARDS["ENCLOSURE BUILDER"]),
        (NestType.CAVITY, CARDS["NEST BOX BUILDER"]),
        (NestType.PLATFORM, CARDS["PLATFORM BUILDER"]),
        (NestType.BOWL, CARDS["WILDLIFE GARDENER"]),
    ],
)
def test_star_nests_count_as_every_nest_type_and_no_nest_counts_as_none(nest, card):
    four_star = board_with(*[make_bird(nest=NestType.STAR) for _ in range(4)])
    assert card.score(four_star) == 4
    four_none = board_with(*[make_bird(nest=None, nest_size=0) for _ in range(4)])
    assert card.score(four_none) == 0


def test_birdfeeder_counts_birds_that_can_pay_with_seed_in_a_choice_of_foods():
    union = [make_bird(cost=UnionFoodCost(Food.SEED, Food.FISH)) for _ in range(5)]
    assert CARDS["BIRD FEEDER"].score(board_with(*union)) == 3


def test_food_web_expert_does_not_count_free_birds_or_mixed_costs():
    birds = [
        make_bird(cost=SumFoodCost()),
        make_bird(cost=SumFoodCost(Food.WORM, "WILD")),
        make_bird(cost=UnionFoodCost(Food.WORM, Food.SEED)),
        make_bird(cost=SumFoodCost(Food.WORM)),
    ]
    assert CARDS["FOOD WEB EXPERT"].score(board_with(*birds)) == 2


def test_omnivore_expert_counts_wild_in_any_position():
    birds = [make_bird(cost=SumFoodCost("WILD")), make_bird(cost=SumFoodCost(Food.FISH, "WILD", "WILD"))]
    assert CARDS["OMNIVORE EXPERT"].score(board_with(*birds)) == 4


@pytest.mark.parametrize(
    "rows, expected",
    [
        ((0, 0, 0), 0),
        ((3, 2, 1), 2),
        ((2, 2, 2), 4),
        ((5, 5, 5), 10),
        ((5, 0, 5), 0),
    ],
)
def test_ecologist_scores_two_per_bird_in_the_smallest_habitat(rows, expected):
    state = new_player()
    for habitat, count in zip(ROWS, rows):
        state.board.rows[habitat] = [BirdState(bird=make_bird(habitats=[habitat])) for _ in range(count)]
    assert CARDS["ECOLOGIST"].score(state) == expected


def test_bird_counter_and_falconer_use_power_types():
    flock = [
        make_bird(ability=a)
        for a in (
            abilities.TuckAndDraw(),
            abilities.OtherPlaysBirdTuck(F),
            abilities.DiscardFoodTuckTwo(Food.SEED),
        )
    ]
    hunt = [make_bird(ability=a) for a in (abilities.HuntForFood(Food.FISH), abilities.HuntForBird(50))]
    other = [make_bird(ability=a) for a in (abilities.LayEggOnAnyBird(), abilities.Scavenge(), abilities.NoAbility())]
    state = board_with(*flock, *hunt, *other)
    assert CARDS["BIRD COUNTER"].score(state) == 6
    assert CARDS["FALCONER"].score(state) == 4


def test_breeding_manager_counts_birds_not_eggs():
    state = board_with(
        (make_bird(nest_size=9), {"eggs": 9}),
        (make_bird(nest_size=6), {"eggs": 4}),
        (make_bird(nest_size=6), {"eggs": 3}),
    )
    assert CARDS["BREEDING MANAGER"].score(state) == 2


# ---------------------------------------------------------------------------
# Whole-set properties
# ---------------------------------------------------------------------------


def test_there_are_26_distinct_core_bonus_cards():
    assert len(BONUS_CARDS) == 26
    assert len({card.name for card in BONUS_CARDS}) == 26


def test_every_bonus_card_has_a_description_that_names_its_scoring():
    for card in BONUS_CARDS:
        first, *rest = card.description().splitlines()
        assert first and rest, card.name
        table_from_description(card.description())  # parses


def test_no_card_scores_on_an_empty_board():
    for card in BONUS_CARDS:
        assert card.score(new_player()) == 0, card.name


def test_every_card_scores_without_error_on_real_birds():
    """Catches attribute mix-ups (e.g. food_cost vs food_costs) that only appear on real bird data."""
    rng = random.Random(1234)
    for _ in range(200):
        sample = rng.sample(BIRDS, 15)
        state = board_with(*[(b, {"eggs": rng.randint(0, max(b.nest_size, 0))}) for b in sample])
        hand(state, *rng.sample(BIRDS, rng.randint(0, 9)))
        for card in BONUS_CARDS:
            points = card.score(state)
            assert isinstance(points, int) and 0 <= points <= 30, (card.name, points)


@pytest.mark.parametrize("name", ["CANVASBACK", "RED-HEADED WOODPECKER"])
def test_real_birds_that_the_anatomist_should_count(name):
    bird = next(b for b in BIRDS if b.name == name)
    assert CARDS["ANATOMIST"].score(board_with(bird, bird)) == 3


def test_real_trumpeter_swan_is_not_an_anatomist_bird():
    bird = next(b for b in BIRDS if b.name == "TRUMPETER SWAN")
    assert CARDS["ANATOMIST"].score(board_with(bird, bird)) == 0


# ---------------------------------------------------------------------------
# The generic card classes
# ---------------------------------------------------------------------------


def test_count_card_scores_per_matching_bird_and_reads_its_description_from_its_fields():
    card = CountBonusCard("BIG", lambda s: s.bird.wingspan > 50, "Big birds", points_each=3)
    state = board_with(make_bird(wingspan=51), make_bird(wingspan=51), make_bird(wingspan=50))
    assert card.score(state) == 6
    assert card.description() == "Big birds\n3 points per bird"


def test_a_count_card_worth_one_point_says_point_not_points():
    card = CountBonusCard("ONE", lambda s: True, "Any bird", points_each=1)
    assert card.description().endswith("1 point per bird")


def test_tiered_card_uses_the_highest_tier_reached_whatever_order_the_tiers_are_written_in():
    for tiers in ([(2, 3), (4, 7)], [(4, 7), (2, 3)]):
        card = TieredBonusCard("T", lambda s: True, "Any bird", tiers=tiers)
        scores = [card.score(board_with(*[make_bird() for _ in range(n)])) for n in range(6)]
        assert scores == [0, 0, 3, 3, 7, 7]
        assert card.description() == "Any bird\n2 to 3 birds: 3 points\n4+ birds: 7 points"


def test_tiered_card_with_a_single_bird_tier_and_a_capped_top_tier():
    card = TieredBonusCard("T", lambda s: True, "Any bird", tiers=[(1, 1), (2, 4), (5, 9)], max_count=5)
    assert card.description() == "Any bird\n1 bird: 1 point\n2 to 4 birds: 4 points\n5 birds: 9 points"


def test_cards_are_equal_by_value_and_the_name_is_a_plain_field():
    assert FakeBonus("A") == FakeBonus("A")
    assert CARDS["ANATOMIST"].name == "ANATOMIST"


def test_matching_bird_counts_handshake_with_wingsearch():
    to_check = sorted(
        [
            bc
            for bc in BONUS_CARDS
            if isinstance(bc, TieredBonusCard | CountBonusCard) and bc.name not in ["BREEDING MANAGER", "OOLOGIST"]
        ],
        key=lambda bc: bc.name,
    )
    counts = {card.name: 0 for card in to_check}

    for bird in BIRDS:
        for card in to_check:
            if card.predicate(BirdState(bird)):
                counts[card.name] += 1

    assert counts == {
        "ANATOMIST": 44,
        "BACKYARD BIRDER": 77,
        "BIRD COUNTER": 27,
        "BIRD FEEDER": 78,
        "CARTOGRAPHER": 38,
        "ENCLOSURE BUILDER": 59,
        "FALCONER": 23,
        "FISHERY MANAGER": 31,
        "FOOD WEB EXPERT": 19,
        "FORESTER": 44,
        "HISTORIAN": 20,
        "LARGE BIRD SPECIALIST": 61,
        "NEST BOX BUILDER": 57,
        "OMNIVORE EXPERT": 31,
        "PASSERINE SPECIALIST": 63,
        "PHOTOGRAPHER": 63,
        "PLATFORM BUILDER": 56,
        "PRAIRIE MANAGER": 33,
        "RODENTOLOGIST": 26,
        "VITICULTURALIST": 38,
        "WETLAND SCIENTIST": 48,
        "WILDLIFE GARDENER": 57,
    }
