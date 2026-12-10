import re
from dataclasses import dataclass

from wingspan.ability import AbilityType
from wingspan.bird import Habitat, NestType
from wingspan.board import BirdState, PlayerState
from wingspan.bonus import BonusCard, CountBonusCard, TieredBonusCard, describe_tiers, points_for_tiers
from wingspan.food import Food, SumFoodCost, UnionFoodCost

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^A-Z]+", name.upper()) if t]


def _name_has_word(name: str, words: tuple[str, ...]) -> bool:
    """True if any word in the name starts with one of `words`.

    Prefix matching on whole words lets "GOLD" match GOLDFINCH and GOLDEN-CROWNED
    but stops "RED" matching BARRED.
    """
    return any(token.startswith(word) for token in _tokens(name) for word in words)


def _has_nest(state: BirdState, nest: NestType) -> bool:
    # Star nests count as every nest type. nest_type is None for birds with no nest.
    return state.bird.nest_type in (nest, NestType.STAR)


def _only_habitat(state: BirdState, habitat: Habitat) -> bool:
    return set(state.bird.habitats) == {habitat}


def _food_costs(state: BirdState) -> tuple[Food | str, ...]:
    """The foods in a bird's cost: Food members and/or the literal string 'WILD'."""
    cost = state.bird.food_cost
    assert isinstance(cost, (SumFoodCost, UnionFoodCost))
    return cost.food_costs


def _eats(state: BirdState, food: Food | str) -> bool:
    return food in _food_costs(state)


def _ability_type(state: BirdState) -> AbilityType | None:
    return state.bird.ability.ability_type()


# ---------------------------------------------------------------------------
# Word lists
# ---------------------------------------------------------------------------

# Base-game appendix list. Two printings of the appendix I found disagree on
# KENTUCKY vs MEADOW/PRAIRIE, so all three are included.
GEOGRAPHY_WORDS = (
    "AMERICAN",
    "ATLANTIC",
    "BALTIMORE",
    "CALIFORNIA",
    "CANADA",
    "CAROLINA",
    "CHIHUAHUAN",
    "EASTERN",
    "INCA",
    "KENTUCKY",
    "MEADOW",
    "MISSISSIPPI",
    "MOUNTAIN",
    "NORTHERN",
    "PRAIRIE",
    "SANDHILL",
    "SAVANNAH",
    "WESTERN",
)

# This is the Wingspan Asia list, which covers every bird to date. It is a
# superset of the base-game list, so a few words may not apply to core-only games.
COLOR_WORDS = (
    "ASH",
    "AZURE",
    "BAY",
    "BLACK",
    "BLUE",
    "BOBWHITE",  # I don't see another way to include NORTHERN BOBWHITE but exclude, e.g., BARRED OWL
    "BRONZE",
    "BROWN",
    "CERULEAN",
    "CHESTNUT",
    "COAL",
    "CRIMSON",
    "EMERALD",
    "FERRUGINOUS",
    "FIRE",
    "GOLD",
    "GRAY",
    "GREEN",
    "INDIGO",
    "LAZULI",
    "OLIVE",
    "ORANGE",
    "PINK",
    "PLUMBEOUS",
    "PURPLE",
    "RED",
    "ROSE",
    "RUBY",
    "RUDDY",
    "RUFOUS",
    "SILVER",
    "SNOW",
    "SULPHUR",
    "TAWNY",
    "TEAL",
    "VERDITER",
    "VIOLET",
    "WHITE",
    "YELLOW",
)


# Official appendix list, plus TUFT (not in the appendix, so Tufted Titmouse counts
# here; delete it to follow the rules strictly).
BODY_PART_WORDS = (
    "BACK",
    "BEAK",
    "BELLY",
    "BILL",
    "BREAST",
    "CAP",
    "CHIN",
    "COLLAR",
    "CREST",
    "CROWN",
    "EYE",
    "FACE",
    "HEAD",
    "NECK",
    "RUMP",
    "SHOULDER",
    "TAIL",
    "THROAT",
    "TUFT",
    "WING",
)

# Forms that the regular rule in _word_forms can't build.
_IRREGULAR_FORMS = {"BELLY": "BELLIED", "CAP": "CAPPED"}


def _word_forms(word: str) -> tuple[str, ...]:
    """The word itself plus its adjective form: BILL -> BILLED, FACE -> FACED, BELLY -> BELLIED."""
    if word in _IRREGULAR_FORMS:
        return (word, _IRREGULAR_FORMS[word])
    if word.endswith("E"):
        return (word, word + "D")
    return (word, word + "ED")


_BODY_PART_FORMS = tuple(form for word in BODY_PART_WORDS for form in _word_forms(word))


def _has_body_part(name: str) -> bool:
    """True if a word in the name is a body part, its adjective form, or ends in one.

    Matching whole words that end in the body part picks up compounds like CANVASBACK,
    GOLDENEYE, REDHEAD and WAXWING. It rejects TRUMPETER (RUMP in the middle) and
    CAPE (CAP is a prefix, but CAPE isn't a form of it).
    """
    return any(token.endswith(form) for token in _tokens(name) for form in _BODY_PART_FORMS)


def _is_named_after_a_person(state: BirdState) -> bool:
    # The appendix defines this as any bird with 's in its name.
    name = state.bird.name.upper()
    return "'S" in name or "\u2019S" in name


def _eats_only_worms(state: BirdState) -> bool:
    cost = _food_costs(state)
    return bool(cost) and all(food == Food.WORM for food in cost)


# ---------------------------------------------------------------------------
# Cards that don't count birds on the board
# ---------------------------------------------------------------------------


@dataclass
class Ecologist(BonusCard):
    name: str = "ECOLOGIST"

    def description(self) -> str:
        return "Birds in your habitat with the fewest birds\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        # Ties are fine: the fewest is the fewest.
        fewest = min(len(row) for row in player_state.board.rows.values())
        return 2 * fewest


@dataclass
class VisionaryLeader(BonusCard):
    name: str = "VISIONARY LEADER"
    tiers: tuple[tuple[int, int], ...] = ((5, 4), (8, 7))

    def description(self) -> str:
        return f"Birds in your hand at end of game\n{describe_tiers(self.tiers)}"

    def score(self, player_state: PlayerState) -> int:
        return points_for_tiers(len(player_state.birds_in_hand), self.tiers)


BONUS_CARDS: list[BonusCard] = [
    # Name-based cards
    TieredBonusCard(
        "ANATOMIST",
        lambda s: _has_body_part(s.bird.name),
        "Birds with body parts in their names",
        tiers=[(2, 3), (4, 7)],
    ),
    TieredBonusCard(
        "CARTOGRAPHER",
        lambda s: _name_has_word(s.bird.name, GEOGRAPHY_WORDS),
        "Birds with geography terms in their names",
        tiers=[(2, 3), (4, 7)],
    ),
    TieredBonusCard(
        "PHOTOGRAPHER",
        lambda s: _name_has_word(s.bird.name, COLOR_WORDS),
        "Birds with colors in their names",
        tiers=[(4, 3), (6, 6)],
    ),
    CountBonusCard("HISTORIAN", _is_named_after_a_person, "Birds named after a person", points_each=2),
    # Wingspan and points cards
    TieredBonusCard(
        "BACKYARD BIRDER",
        lambda s: s.bird.points < 4,
        "Birds worth less than 4 points",
        tiers=[(5, 3), (7, 6)],
    ),
    TieredBonusCard(
        "LARGE BIRD SPECIALIST",
        lambda s: s.bird.wingspan > 65,
        "Birds with wingspans over 65 cm",
        tiers=[(4, 3), (6, 6)],
    ),
    TieredBonusCard(
        "PASSERINE SPECIALIST",
        lambda s: s.bird.wingspan <= 30,
        "Birds with wingspans 30 cm or less",
        tiers=[(4, 3), (6, 6)],
    ),
    # Habitat cards
    Ecologist(),
    TieredBonusCard(
        "FORESTER",
        lambda s: _only_habitat(s, Habitat.FOREST),
        "Birds that can only live in the forest",
        tiers=[(3, 4), (5, 8)],
        max_count=5,
    ),
    TieredBonusCard(
        "PRAIRIE MANAGER",
        lambda s: _only_habitat(s, Habitat.GRASSLAND),
        "Birds that can only live in grassland",
        tiers=[(2, 3), (4, 8)],
    ),
    TieredBonusCard(
        "WETLAND SCIENTIST",
        lambda s: _only_habitat(s, Habitat.WETLANDS),
        "Birds that can only live in wetland",
        tiers=[(3, 3), (5, 7)],
        max_count=5,
    ),
    # Food cards
    TieredBonusCard(
        "BIRD FEEDER",
        lambda s: _eats(s, Food.SEED),
        "Birds that eat seed",
        tiers=[(5, 3), (8, 7)],
    ),
    TieredBonusCard(
        "FISHERY MANAGER",
        lambda s: _eats(s, Food.FISH),
        "Birds that eat fish",
        tiers=[(2, 3), (4, 8)],
    ),
    TieredBonusCard(
        "VITICULTURALIST",
        lambda s: _eats(s, Food.FRUIT),
        "Birds that eat fruit",
        tiers=[(2, 3), (4, 7)],
    ),
    CountBonusCard("RODENTOLOGIST", lambda s: _eats(s, Food.MOUSE), "Birds that eat rodents", points_each=2),
    CountBonusCard("OMNIVORE EXPERT", lambda s: _eats(s, "WILD"), "Birds that eat wild (any food)", points_each=2),
    CountBonusCard("FOOD WEB EXPERT", _eats_only_worms, "Birds that eat only invertebrates", points_each=2),
    # Nest cards (a star nest counts as every nest type)
    TieredBonusCard(
        "ENCLOSURE BUILDER",
        lambda s: _has_nest(s, NestType.GROUND),
        "Birds with ground nests",
        tiers=[(4, 4), (6, 7)],
    ),
    TieredBonusCard(
        "NEST BOX BUILDER",
        lambda s: _has_nest(s, NestType.CAVITY),
        "Birds with cavity nests",
        tiers=[(4, 4), (6, 7)],
    ),
    TieredBonusCard(
        "PLATFORM BUILDER",
        lambda s: _has_nest(s, NestType.PLATFORM),
        "Birds with platform nests",
        tiers=[(4, 4), (6, 7)],
    ),
    TieredBonusCard(
        "WILDLIFE GARDENER",
        lambda s: _has_nest(s, NestType.BOWL),
        "Birds with bowl nests",
        tiers=[(4, 4), (6, 7)],
    ),
    # Power cards
    CountBonusCard(
        "BIRD COUNTER",
        lambda s: _ability_type(s) == AbilityType.FLOCK,
        "Birds with a flocking power",
        points_each=2,
    ),
    CountBonusCard(
        "FALCONER",
        lambda s: _ability_type(s) == AbilityType.HUNT,
        "Birds with a predator power",
        points_each=2,
    ),
    # Egg and hand cards
    CountBonusCard("BREEDING MANAGER", lambda s: s.eggs >= 4, "Birds with at least 4 eggs laid on them", points_each=1),
    TieredBonusCard(
        "OOLOGIST",
        lambda s: s.eggs >= 1,
        "Birds with at least 1 egg laid on them",
        tiers=[(7, 3), (9, 6)],
    ),
    VisionaryLeader(),
]
