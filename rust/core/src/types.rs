//! Basic card and food types shared across the engine.

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
#[repr(u8)]
pub enum Food {
    Worm,
    Seed,
    Fruit,
    Fish,
    Mouse,
}

impl Food {
    pub const ALL: [Food; 5] = [Food::Worm, Food::Seed, Food::Fruit, Food::Fish, Food::Mouse];
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
#[repr(u8)]
pub enum Habitat {
    Forest,
    Grassland,
    Wetlands,
}

impl Habitat {
    pub const ALL: [Habitat; 3] = [Habitat::Forest, Habitat::Grassland, Habitat::Wetlands];
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum NestType {
    None,
    Platform,
    Bowl,
    Cavity,
    Ground,
    /// Wild nest: counts as every other type.
    Star,
}

impl NestType {
    /// Whether this bird's nest counts as `wanted` (a star nest counts as any type).
    pub fn counts_as(self, wanted: NestType) -> bool {
        self == wanted || self == NestType::Star
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CostItem {
    Of(Food),
    Wild,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FoodCost {
    /// Pay every item (a missing food can be replaced by two of anything).
    Sum(&'static [CostItem]),
    /// Pay one of these foods.
    Union(&'static [Food]),
}

/// A bird's power. Foods are bitmasks over `Food as u8` where noted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Power {
    /// No power (white, never activates).
    None,
    // Brown
    LayEggOnAnyBird,
    LayEggOnThisBird,
    AllPlayersLayOnNest(NestType),
    TuckAndDraw,
    DiscardFoodTuckTwo(Food),
    TuckAndLayEggOnThis,
    TuckAndLayEggOnAnyBird,
    TuckThenGain(u8),
    HuntForFood(Food),
    /// Tuck the top deck card if its wingspan is strictly below the limit, otherwise discard it.
    HuntForBird(u16),
    GainFoodIfAvailable {
        restrict: u8,
        cache: bool,
    },
    EatEggs(u8),
    BirdfeederDraft,
    CacheFromSupply(Food),
    GainFromSupply(Food),
    AllPlayersGainFromSupply(Food),
    TradeFood,
    AllPlayersDraw,
    DrawOne,
    DiscardEggDrawTwo,
    DrawThenDiscardAtEnd(u8),
    BenefitForSmallest(Habitat),
    MoveIfRightmost,
    RepeatBrownPower {
        hunt_only: bool,
    },
    // White (when played)
    GainThreeFromSupply(Food),
    BirdCardDraft,
    LayOnTypedNests(NestType),
    DrawTwoBonusKeepOne,
    DrawTwo,
    PlayAdditionalBird,
    GainAllFromFeeder(Food),
    DrawAllFromTray,
    // Pink (once between turns)
    BroodParasite(NestType),
    Scavenge,
    OtherPlaysBirdGainFood {
        habitat: Habitat,
        food: Food,
    },
    OtherPlaysBirdTuck(Habitat),
    OtherGainsFoodCache(Food),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Color {
    Brown,
    Pink,
    White,
}

impl Power {
    pub fn color(self) -> Color {
        use Power::*;
        match self {
            None
            | GainThreeFromSupply(_)
            | BirdCardDraft
            | LayOnTypedNests(_)
            | DrawTwoBonusKeepOne
            | DrawTwo
            | PlayAdditionalBird
            | GainAllFromFeeder(_)
            | DrawAllFromTray => Color::White,
            BroodParasite(_)
            | Scavenge
            | OtherPlaysBirdGainFood { .. }
            | OtherPlaysBirdTuck(_)
            | OtherGainsFoodCache(_) => Color::Pink,
            _ => Color::Brown,
        }
    }

    /// Predator powers (what "repeat a hunt" can repeat).
    pub fn is_hunt(self) -> bool {
        matches!(self, Power::HuntForFood(_) | Power::HuntForBird(_))
    }
}

#[derive(Clone, Copy, Debug)]
pub struct BirdCard {
    pub name: &'static str,
    pub habitats: &'static [Habitat],
    pub cost: FoodCost,
    pub points: u8,
    pub nest: NestType,
    pub nest_size: u8,
    pub wingspan: u16,
    pub power: Power,
    /// A flocking power (tucking cards behind birds).
    pub flock: bool,
    /// The power as printed on the card, e.g. `WHEN ACTIVATED: Gain 1 SEED ...` (empty for no power).
    pub text: &'static str,
}

/// A set of bird cards, as a bitmask over card indices.
pub type BirdMask = [u64; 3];

pub fn mask_contains(mask: &BirdMask, card: u8) -> bool {
    mask[card as usize / 64] >> (card % 64) & 1 == 1
}

#[derive(Clone, Copy, Debug)]
pub enum BonusRule {
    /// Points for each of your birds in `birds`.
    Count {
        birds: BirdMask,
        each: u8,
    },
    /// Points of the highest tier reached by the number of your birds in `birds`.
    Tiered {
        birds: BirdMask,
        tiers: &'static [(u8, u8)],
    },
    /// Points per bird with at least `min_eggs` eggs.
    EggCountEach {
        min_eggs: u8,
        each: u8,
    },
    EggCountTiered {
        min_eggs: u8,
        tiers: &'static [(u8, u8)],
    },
    /// 2 points per bird in your habitat with the fewest birds.
    Ecologist,
    /// Tiers on the number of bird cards left in hand.
    VisionaryLeader {
        tiers: &'static [(u8, u8)],
    },
}

#[derive(Clone, Copy, Debug)]
pub struct BonusCard {
    pub name: &'static str,
    pub rule: BonusRule,
    pub text: &'static str,
}

/// A bird on a player's board.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub struct BirdSlot {
    pub card: u8,
    pub eggs: u8,
    pub cached: u8,
    pub tucked: u8,
    /// Pink power available again (once between this player's turns).
    pub pink_ready: bool,
}
