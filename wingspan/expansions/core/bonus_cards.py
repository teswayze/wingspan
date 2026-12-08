import re

from wingspan.ability import AbilityType
from wingspan.bird import Habitat, NestType
from wingspan.board import PlayerState
from wingspan.bonus import BonusCard
from wingspan.food import Food

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _count(player_state: PlayerState, predicate) -> int:
    return sum(1 for state in player_state.board.all_birds() if predicate(state))


def _tiered(count: int, tiers: tuple[tuple[int, int], ...]) -> int:
    """tiers is (minimum count, points) pairs, highest minimum first."""
    for minimum, points in tiers:
        if count >= minimum:
            return points
    return 0


def _tokens(name: str) -> list[str]:
    return [t for t in re.split(r"[^A-Z]+", name.upper()) if t]


def _name_has_word(name: str, words: tuple[str, ...]) -> bool:
    """True if any word in the name starts with one of `words`.

    Prefix matching on whole words lets "GOLD" match GOLDFINCH and GOLDEN-CROWNED
    but stops "RED" matching BARRED.
    """
    return any(token.startswith(word) for token in _tokens(name) for word in words)


def _has_nest(state, nest: NestType) -> bool:
    # Star nests count as every nest type. nest_type is None for birds with no nest.
    return state.bird.nest_type in (nest, NestType.STAR)


def _only_habitat(state, habitat: Habitat) -> bool:
    return set(state.bird.habitats) == {habitat}


def _eats(state, food: Food | str) -> bool:
    # food_cost.food_cost holds Food members and/or the literal string 'WILD'.
    return food in state.bird.food_cost.food_costs


def _ability_type(state) -> AbilityType | None:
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


# ---------------------------------------------------------------------------
# Name-based cards
# ---------------------------------------------------------------------------


class Anatomist(BonusCard):
    def description(self) -> str:
        return "Birds with body parts in their names\n2 to 3 birds: 3 points\n4+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _has_body_part(s.bird.name))
        return _tiered(count, ((4, 7), (2, 3)))


class Cartographer(BonusCard):
    def description(self) -> str:
        return "Birds with geography terms in their names\n2 to 3 birds: 3 points\n4+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _name_has_word(s.bird.name, GEOGRAPHY_WORDS))
        return _tiered(count, ((4, 7), (2, 3)))


class Photographer(BonusCard):
    def description(self) -> str:
        return "Birds with colors in their names\n4 to 5 birds: 3 points\n6+ birds: 6 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _name_has_word(s.bird.name, COLOR_WORDS))
        return _tiered(count, ((6, 6), (4, 3)))


class Historian(BonusCard):
    def description(self) -> str:
        return "Birds named after a person\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        # The appendix defines this as any bird with 's in its name.
        count = _count(player_state, lambda s: "'S" in s.bird.name.upper() or "\u2019S" in s.bird.name.upper())
        return 2 * count


# ---------------------------------------------------------------------------
# Wingspan and points cards
# ---------------------------------------------------------------------------


class BackyardBirder(BonusCard):
    def description(self) -> str:
        return "Birds worth less than 4 points\n5 to 6 birds: 3 points\n7+ birds: 6 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: s.bird.points < 4)
        return _tiered(count, ((7, 6), (5, 3)))


class LargeBirdSpecialist(BonusCard):
    def description(self) -> str:
        return "Birds with wingspans over 65 cm\n4 to 5 birds: 3 points\n6+ birds: 6 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: s.bird.wingspan > 65)
        return _tiered(count, ((6, 6), (4, 3)))


class PasserineSpecialist(BonusCard):
    def description(self) -> str:
        return "Birds with wingspans 30 cm or less\n4 to 5 birds: 3 points\n6+ birds: 6 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: s.bird.wingspan <= 30)
        return _tiered(count, ((6, 6), (4, 3)))


# ---------------------------------------------------------------------------
# Habitat cards
# ---------------------------------------------------------------------------


class Ecologist(BonusCard):
    def description(self) -> str:
        return "Birds in your habitat with the fewest birds\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        # Ties are fine: the fewest is the fewest.
        fewest = min(len(row) for row in player_state.board.rows.values())
        return 2 * fewest


class Forester(BonusCard):
    def description(self) -> str:
        return "Birds that can only live in the forest\n3 to 4 birds: 4 points\n5 birds: 8 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _only_habitat(s, Habitat.FOREST))
        return _tiered(count, ((5, 8), (3, 4)))


class PrairieManager(BonusCard):
    def description(self) -> str:
        return "Birds that can only live in grassland\n2 to 3 birds: 3 points\n4+ birds: 8 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _only_habitat(s, Habitat.GRASSLAND))
        return _tiered(count, ((4, 8), (2, 3)))


class WetlandScientist(BonusCard):
    def description(self) -> str:
        return "Birds that can only live in wetland\n3 to 4 birds: 3 points\n5 birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _only_habitat(s, Habitat.WETLANDS))
        return _tiered(count, ((5, 7), (3, 3)))


# ---------------------------------------------------------------------------
# Food cards
# ---------------------------------------------------------------------------


class BirdFeeder(BonusCard):
    def description(self) -> str:
        return "Birds that eat seed\n5 to 7 birds: 3 points\n8+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _eats(s, Food.SEED))
        return _tiered(count, ((8, 7), (5, 3)))


class FisheryManager(BonusCard):
    def description(self) -> str:
        return "Birds that eat fish\n2 to 3 birds: 3 points\n4+ birds: 8 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _eats(s, Food.FISH))
        return _tiered(count, ((4, 8), (2, 3)))


class Viticulturalist(BonusCard):
    def description(self) -> str:
        return "Birds that eat fruit\n2 to 3 birds: 3 points\n4+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _eats(s, Food.FRUIT))
        return _tiered(count, ((4, 7), (2, 3)))


class Rodentologist(BonusCard):
    def description(self) -> str:
        return "Birds that eat rodents\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        return 2 * _count(player_state, lambda s: _eats(s, Food.MOUSE))


class OmnivoreExpert(BonusCard):
    def description(self) -> str:
        return "Birds that eat wild (any food)\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        return 2 * _count(player_state, lambda s: _eats(s, "WILD"))


class FoodWebExpert(BonusCard):
    def description(self) -> str:
        return "Birds that eat only invertebrates\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        def only_worms(state) -> bool:
            cost = state.bird.food_cost.food_costs
            return bool(cost) and all(food == Food.WORM for food in cost)

        return 2 * _count(player_state, only_worms)


# ---------------------------------------------------------------------------
# Nest cards (a star nest counts as every nest type)
# ---------------------------------------------------------------------------


class EnclosureBuilder(BonusCard):
    def description(self) -> str:
        return "Birds with ground nests\n4 to 5 birds: 4 points\n6+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _has_nest(s, NestType.GROUND))
        return _tiered(count, ((6, 7), (4, 4)))


class NestBoxBuilder(BonusCard):
    def description(self) -> str:
        return "Birds with cavity nests\n4 to 5 birds: 4 points\n6+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _has_nest(s, NestType.CAVITY))
        return _tiered(count, ((6, 7), (4, 4)))


class PlatformBuilder(BonusCard):
    def description(self) -> str:
        return "Birds with platform nests\n4 to 5 birds: 4 points\n6+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _has_nest(s, NestType.PLATFORM))
        return _tiered(count, ((6, 7), (4, 4)))


class WildlifeGardener(BonusCard):
    def description(self) -> str:
        return "Birds with bowl nests\n4 to 5 birds: 4 points\n6+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: _has_nest(s, NestType.BOWL))
        return _tiered(count, ((6, 7), (4, 4)))


# ---------------------------------------------------------------------------
# Power cards
# ---------------------------------------------------------------------------


class BirdCounter(BonusCard):
    def description(self) -> str:
        return "Birds with a flocking power\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        return 2 * _count(player_state, lambda s: _ability_type(s) == AbilityType.FLOCK)


class Falconer(BonusCard):
    def description(self) -> str:
        return "Birds with a predator power\n2 points per bird"

    def score(self, player_state: PlayerState) -> int:
        return 2 * _count(player_state, lambda s: _ability_type(s) == AbilityType.HUNT)


# ---------------------------------------------------------------------------
# Egg and hand cards
# ---------------------------------------------------------------------------


class BreedingManager(BonusCard):
    def description(self) -> str:
        return "Birds with at least 4 eggs laid on them\n1 point per bird"

    def score(self, player_state: PlayerState) -> int:
        return _count(player_state, lambda s: s.eggs >= 4)


class Oologist(BonusCard):
    def description(self) -> str:
        return "Birds with at least 1 egg laid on them\n7 to 8 birds: 3 points\n9+ birds: 6 points"

    def score(self, player_state: PlayerState) -> int:
        count = _count(player_state, lambda s: s.eggs >= 1)
        return _tiered(count, ((9, 6), (7, 3)))


class VisionaryLeader(BonusCard):
    def description(self) -> str:
        return "Birds in your hand at end of game\n5 to 7 birds: 4 points\n8+ birds: 7 points"

    def score(self, player_state: PlayerState) -> int:
        return _tiered(len(player_state.birds_in_hand), ((8, 7), (5, 4)))


BONUS_CARDS: list[BonusCard] = [
    Anatomist(),
    BackyardBirder(),
    BirdCounter(),
    BirdFeeder(),
    BreedingManager(),
    Cartographer(),
    Ecologist(),
    EnclosureBuilder(),
    Falconer(),
    FisheryManager(),
    FoodWebExpert(),
    Forester(),
    Historian(),
    LargeBirdSpecialist(),
    NestBoxBuilder(),
    OmnivoreExpert(),
    Oologist(),
    PasserineSpecialist(),
    Photographer(),
    PlatformBuilder(),
    PrairieManager(),
    Rodentologist(),
    VisionaryLeader(),
    Viticulturalist(),
    WetlandScientist(),
    WildlifeGardener(),
]
