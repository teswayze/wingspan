//! Decisions a player can be asked to make. Options are always listed in a canonical order, and a response
//! is an index into that list.

use arrayvec::ArrayVec;

use crate::types::{Food, Habitat};

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Action {
    PlayBird,
    GainFood,
    LayEggs,
    DrawCards,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum FoodDie {
    Worm,
    Seed,
    Fruit,
    Fish,
    Mouse,
    WormOrSeed,
}

impl FoodDie {
    pub const ALL: [FoodDie; 6] = [
        FoodDie::Worm,
        FoodDie::Seed,
        FoodDie::Fruit,
        FoodDie::Fish,
        FoodDie::Mouse,
        FoodDie::WormOrSeed,
    ];

    /// The foods this face shows, as a bitmask over `Food as u8`.
    pub fn faces(self) -> u8 {
        match self {
            FoodDie::WormOrSeed => 1 << Food::Worm as u8 | 1 << Food::Seed as u8,
            other => 1 << other as u8,
        }
    }

    pub fn meets(self, restriction: u8) -> bool {
        self.faces() & restriction != 0
    }
}

/// Bitmask with every food type.
pub const ANY_FOOD: u8 = 0b11111;

/// A bird on the deciding player's own board.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Slot {
    pub habitat: Habitat,
    pub index: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Choice {
    Action(Action),
    /// A bird card (in hand, in the tray, ...).
    Bird(u8),
    Bonus(u8),
    Food(Food),
    Habitat(Habitat),
    Yes,
    No,
    Die(FoodDie),
    Slot(Slot),
    /// Draw the top card of the deck.
    Deck,
    /// A seat at the table.
    Player(u8),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Prompt {
    SetupDiscard,
    ChooseAction,
    ChooseBirdToPlay,
    ChooseHabitat(u8),
    PayFood {
        left: u8,
    },
    DiscardEggFrom,
    ResetFeeder(FoodDie),
    FeederDie,
    DieFace(FoodDie),
    DiscardBirdForFood,
    DiscardFoodForEgg,
    DiscardEggForCard,
    DiscardBird,
    DiscardFood,
    TuckBird,
    LayEggOn,
    CardSource,
    /// "Activate this bird's power?"
    Activate(u8),
    /// Cache the food just gained from the feeder instead of keeping it?
    CacheGained(Food),
    /// Choose a food to gain from the supply.
    GainFromSupply,
    TradeAway,
    TradeFor,
    /// All dice show the food: reset the feeder instead of taking them all?
    ResetInsteadOfTakeAll(Food),
    ChooseFirstEater,
    MoveTo(u8),
    RepeatPower,
    DraftPick,
    KeepBonus,
}

pub const MAX_OPTIONS: usize = 64;

#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct Decision {
    pub player: u8,
    pub prompt: Prompt,
    pub options: ArrayVec<Choice, MAX_OPTIONS>,
}
