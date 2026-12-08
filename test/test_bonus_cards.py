import random
import re
from collections.abc import Callable
from dataclasses import dataclass

import pytest
from support import ScriptedPlayer, hand, make_bird

from wingspan.bird import Bird, Habitat, NestType
from wingspan.board import BirdState, PlayerState
from wingspan.expansions.core import BIRDS, BONUS_CARDS, abilities
from wingspan.expansions.core import bonus_cards as bc
from wingspan.food import Food, SumFoodCost, UnionFoodCost

F, G, WET = Habitat.FOREST, Habitat.GRASSLAND, Habitat.WETLANDS
ROWS = [F, G, WET]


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
    card: type
    good: Callable[[int], Bird | tuple[Bird, dict]]  # the i-th bird that counts
    bad: Callable[[int], Bird | tuple[Bird, dict]]  # the i-th bird that does not
    max_count: int = 12
    in_hand: bool = False  # cards counted in hand rather than on the board


def cost(*items, kind=SumFoodCost):
    return kind(*items)


SPECS = [
    Spec(bc.Anatomist, lambda i: named("CANVASBACK"), lambda i: named("TRUMPETER SWAN")),
    Spec(bc.Cartographer, lambda i: named("EASTERN BLUEBIRD"), lambda i: named("MALLARD")),
    Spec(bc.Photographer, lambda i: named("BLUE JAY"), lambda i: named("MALLARD")),
    Spec(bc.Historian, lambda i: named("COOPER'S HAWK"), lambda i: named("BARN OWL")),
    Spec(bc.BackyardBirder, lambda i: make_bird(points=3), lambda i: make_bird(points=4)),
    Spec(bc.LargeBirdSpecialist, lambda i: make_bird(wingspan=66), lambda i: make_bird(wingspan=65)),
    Spec(bc.PasserineSpecialist, lambda i: make_bird(wingspan=30), lambda i: make_bird(wingspan=31)),
    Spec(bc.Forester, lambda i: make_bird(habitats=[F]), lambda i: make_bird(habitats=[F, G]), max_count=5),
    Spec(bc.PrairieManager, lambda i: make_bird(habitats=[G]), lambda i: make_bird(habitats=[G, WET]), max_count=5),
    Spec(bc.WetlandScientist, lambda i: make_bird(habitats=[WET]), lambda i: make_bird(habitats=[F, WET]), max_count=5),
    Spec(
        bc.BirdFeeder, lambda i: make_bird(cost=cost(Food.SEED, Food.WORM)), lambda i: make_bird(cost=cost(Food.WORM))
    ),
    Spec(bc.FisheryManager, lambda i: make_bird(cost=cost(Food.FISH)), lambda i: make_bird(cost=cost(Food.MOUSE))),
    Spec(
        bc.Viticulturalist,
        lambda i: make_bird(cost=cost(Food.FRUIT, Food.FRUIT)),
        lambda i: make_bird(cost=cost(Food.SEED)),
    ),
    Spec(bc.Rodentologist, lambda i: make_bird(cost=cost(Food.MOUSE)), lambda i: make_bird(cost=cost(Food.FISH))),
    Spec(
        bc.OmnivoreExpert, lambda i: make_bird(cost=cost(Food.SEED, "WILD")), lambda i: make_bird(cost=cost(Food.SEED))
    ),
    Spec(
        bc.FoodWebExpert,
        lambda i: make_bird(cost=cost(Food.WORM, Food.WORM)),
        lambda i: make_bird(cost=cost(Food.WORM, Food.SEED)),
    ),
    Spec(bc.EnclosureBuilder, lambda i: make_bird(nest=NestType.GROUND), lambda i: make_bird(nest=NestType.BOWL)),
    Spec(bc.NestBoxBuilder, lambda i: make_bird(nest=NestType.CAVITY), lambda i: make_bird(nest=NestType.BOWL)),
    Spec(bc.PlatformBuilder, lambda i: make_bird(nest=NestType.PLATFORM), lambda i: make_bird(nest=NestType.BOWL)),
    Spec(bc.WildlifeGardener, lambda i: make_bird(nest=NestType.BOWL), lambda i: make_bird(nest=NestType.CAVITY)),
    Spec(
        bc.BirdCounter,
        lambda i: make_bird(ability=abilities.TuckAndDraw()),
        lambda i: make_bird(ability=abilities.LayEggOnAnyBird()),
    ),
    Spec(
        bc.Falconer,
        lambda i: make_bird(ability=abilities.HuntForFood(Food.FISH)),
        lambda i: make_bird(ability=abilities.LayEggOnAnyBird()),
    ),
    Spec(
        bc.BreedingManager,
        lambda i: (make_bird(nest_size=6), {"eggs": 4}),
        lambda i: (make_bird(nest_size=6), {"eggs": 3}),
    ),
    Spec(bc.Oologist, lambda i: (make_bird(), {"eggs": 1}), lambda i: (make_bird(), {"eggs": 0})),
    Spec(bc.VisionaryLeader, lambda i: make_bird(), lambda i: make_bird(), max_count=12, in_hand=True),
]


def state_for(spec: Spec, count: int) -> PlayerState:
    if spec.in_hand:
        state = new_player()
        hand(state, *[bird for bird in (spec.good(i) for i in range(count)) if isinstance(bird, Bird)])
        return state
    return board_with(*[spec.good(i) for i in range(count)], *[spec.bad(i) for i in range(3)])


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.card.__name__)
def test_score_follows_the_cards_own_description_at_every_count(spec):
    card = spec.card()
    expected = table_from_description(card.description())
    for count in range(spec.max_count + 1):
        assert card.score(state_for(spec, count)) == expected(count), f"{card.name} with {count} qualifying birds"


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.card.__name__)
def test_non_qualifying_birds_alone_score_nothing(spec):
    if not spec.in_hand:
        assert spec.card().score(board_with(*[spec.bad(i) for i in range(5)])) == 0


def test_every_core_bonus_card_is_covered_by_a_spec_or_its_own_tests():
    # Ecologist scores from row sizes rather than a count of qualifying birds, so it has dedicated tests below
    assert {type(card) for card in BONUS_CARDS} == {spec.card for spec in SPECS} | {bc.Ecologist}


# ---------------------------------------------------------------------------
# Spot checks of exact thresholds (written from the card text rather than derived from the code)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "card, count, points",
    [
        (bc.Anatomist, 1, 0),
        (bc.Anatomist, 2, 3),
        (bc.Anatomist, 3, 3),
        (bc.Anatomist, 4, 7),
        (bc.Anatomist, 6, 7),
        (bc.Photographer, 3, 0),
        (bc.Photographer, 4, 3),
        (bc.Photographer, 5, 3),
        (bc.Photographer, 6, 6),
        (bc.Photographer, 9, 6),
        (bc.BackyardBirder, 4, 0),
        (bc.BackyardBirder, 5, 3),
        (bc.BackyardBirder, 6, 3),
        (bc.BackyardBirder, 7, 6),
        (bc.Forester, 2, 0),
        (bc.Forester, 3, 4),
        (bc.Forester, 4, 4),
        (bc.Forester, 5, 8),
        (bc.PrairieManager, 1, 0),
        (bc.PrairieManager, 2, 3),
        (bc.PrairieManager, 3, 3),
        (bc.PrairieManager, 4, 8),
        (bc.WetlandScientist, 2, 0),
        (bc.WetlandScientist, 3, 3),
        (bc.WetlandScientist, 4, 3),
        (bc.WetlandScientist, 5, 7),
        (bc.Oologist, 6, 0),
        (bc.Oologist, 7, 3),
        (bc.Oologist, 8, 3),
        (bc.Oologist, 9, 6),
        (bc.VisionaryLeader, 4, 0),
        (bc.VisionaryLeader, 5, 4),
        (bc.VisionaryLeader, 7, 4),
        (bc.VisionaryLeader, 8, 7),
    ],
)
def test_known_thresholds(card, count, points):
    spec = next(s for s in SPECS if s.card is card)
    assert card().score(state_for(spec, count)) == points


# ---------------------------------------------------------------------------
# Name matching
# ---------------------------------------------------------------------------


def score_of_n_birds_named(card, name: str, n: int) -> int:
    return card.score(board_with(*[named(name) for _ in range(n)]))


@pytest.mark.parametrize(
    "name, counts",
    [
        ("CANVASBACK", True),  # ends in BACK
        ("TUFTED TITMOUSE", True),  # tufted: the card icon shows a tuft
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
    assert score_of_n_birds_named(bc.Anatomist(), name, 2) == (3 if counts else 0)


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
    assert score_of_n_birds_named(bc.Cartographer(), name, 2) == (3 if counts else 0)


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
    assert score_of_n_birds_named(bc.Photographer(), name, 4) == (3 if counts else 0)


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
    assert score_of_n_birds_named(bc.Historian(), name, 1) == (2 if counts else 0)


def test_a_bird_counts_once_even_with_several_matching_words():
    # RED-HEADED WOODPECKER has both a colour and a body part, and a bird scores once per card
    assert score_of_n_birds_named(bc.Anatomist(), "RED-HEADED WOODPECKER", 2) == 3
    assert score_of_n_birds_named(bc.Photographer(), "RED-HEADED WOODPECKER", 4) == 3


# ---------------------------------------------------------------------------
# Rules that need more than a count
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "nest, card",
    [
        (NestType.GROUND, bc.EnclosureBuilder),
        (NestType.CAVITY, bc.NestBoxBuilder),
        (NestType.PLATFORM, bc.PlatformBuilder),
        (NestType.BOWL, bc.WildlifeGardener),
    ],
)
def test_star_nests_count_as_every_nest_type_and_no_nest_counts_as_none(nest, card):
    four_star = board_with(*[make_bird(nest=NestType.STAR) for _ in range(4)])
    assert card().score(four_star) == 4
    four_none = board_with(*[make_bird(nest=None, nest_size=0) for _ in range(4)])
    assert card().score(four_none) == 0


def test_birdfeeder_counts_birds_that_can_pay_with_seed_in_a_choice_of_foods():
    union = [make_bird(cost=UnionFoodCost(Food.SEED, Food.FISH)) for _ in range(5)]
    assert bc.BirdFeeder().score(board_with(*union)) == 3


def test_food_web_expert_does_not_count_free_birds_or_mixed_costs():
    birds = [
        make_bird(cost=SumFoodCost()),
        make_bird(cost=SumFoodCost(Food.WORM, "WILD")),
        make_bird(cost=UnionFoodCost(Food.WORM, Food.SEED)),
        make_bird(cost=SumFoodCost(Food.WORM)),
    ]
    assert bc.FoodWebExpert().score(board_with(*birds)) == 2


def test_omnivore_expert_counts_wild_in_any_position():
    birds = [make_bird(cost=SumFoodCost("WILD")), make_bird(cost=SumFoodCost(Food.FISH, "WILD", "WILD"))]
    assert bc.OmnivoreExpert().score(board_with(*birds)) == 4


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
    assert bc.Ecologist().score(state) == expected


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
    assert bc.BirdCounter().score(state) == 6
    assert bc.Falconer().score(state) == 4


def test_breeding_manager_counts_birds_not_eggs():
    state = board_with(
        (make_bird(nest_size=9), {"eggs": 9}),
        (make_bird(nest_size=6), {"eggs": 4}),
        (make_bird(nest_size=6), {"eggs": 3}),
    )
    assert bc.BreedingManager().score(state) == 2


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


@pytest.mark.parametrize("name", ["CANVASBACK", "TUFTED TITMOUSE"])
def test_real_birds_that_the_anatomist_should_count(name):
    bird = next(b for b in BIRDS if b.name == name)
    assert bc.Anatomist().score(board_with(bird, bird)) == 3


def test_real_trumpeter_swan_is_not_an_anatomist_bird():
    bird = next(b for b in BIRDS if b.name == "TRUMPETER SWAN")
    assert bc.Anatomist().score(board_with(bird, bird)) == 0
