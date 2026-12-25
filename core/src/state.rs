//! Game state. Everything is plain data: cloning a `Game` copies it, including any pending decision.

use arrayvec::ArrayVec;

use crate::board::Board;
use crate::cards::{BIRDS, BONUS_CARDS, NUM_BIRDS};
use crate::decision::{Decision, FoodDie};
use crate::engine::Frame;
use crate::rng::Rng;
use crate::score::{GOAL_TILES, Goal, GoalBoard};
use crate::set::BirdSet;
use crate::types::{CostItem, Food, FoodCost};

pub const MAX_PLAYERS: usize = 5;
pub const NUM_ROUNDS: u8 = 4;

#[derive(Clone, Debug, Default)]
pub struct Player {
    pub food: [u8; 5],
    pub hand: BirdSet,
    pub bonus: ArrayVec<u8, 8>,
    pub board: Board,
    pub actions_left: u8,
    /// Points from each completed end-of-round goal.
    pub goal_points: ArrayVec<u8, 4>,
    pub end_of_turn_discards: u8,
    /// What this player discarded during setup, in order. Hidden from the other players (it is real information
    /// in the state, so searches must not use it for opponents).
    pub setup_log: ArrayVec<crate::decision::Choice, 12>,
}

impl Player {
    pub fn total_food(&self) -> u32 {
        self.food.iter().map(|&n| n as u32).sum()
    }

    /// Whether the food cost of this bird can be paid (a missing food can be replaced by two of anything).
    pub fn can_pay(&self, card: u8) -> bool {
        match BIRDS[card as usize].cost {
            FoodCost::Sum(items) => {
                let mut food = self.food;
                let mut wilds = 0u32;
                for item in items {
                    match item {
                        CostItem::Wild => wilds += 1,
                        CostItem::Of(f) if food[*f as usize] > 0 => food[*f as usize] -= 1,
                        CostItem::Of(_) => wilds += 2,
                    }
                }
                food.iter().map(|&n| n as u32).sum::<u32>() >= wilds
            }
            FoodCost::Union(foods) => {
                let total = self.total_food();
                total >= 2 || (total == 1 && foods.iter().any(|f| self.food[*f as usize] > 0))
            }
        }
    }

    pub fn can_play(&self, card: u8) -> bool {
        self.can_pay(card) && BIRDS[card as usize].habitats.iter().any(|&h| self.board.can_play(h))
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Phase {
    /// Players are discarding down to their starting hands, one seat at a time.
    Setup {
        seat: u8,
    },
    /// Round in progress; `Game::step` says where in a turn we are.
    Playing,
    Over,
}

/// Where we are in the current player's turn.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum TurnStage {
    Start,
    /// An action's frames are running; when they are done the turn is cleaned up.
    Acting,
}

#[derive(Clone, Debug)]
pub struct Game {
    pub players: ArrayVec<Player, MAX_PLAYERS>,
    pub deck: ArrayVec<u8, NUM_BIRDS>,
    pub discard: ArrayVec<u8, NUM_BIRDS>,
    pub tray: ArrayVec<u8, 3>,
    pub bonus_deck: ArrayVec<u8, 26>,
    pub bonus_discard: ArrayVec<u8, 26>,
    pub feeder: ArrayVec<FoodDie, 5>,
    pub goals: [Goal; 4],
    pub goal_board: GoalBoard,
    /// 1 to 4.
    pub round: u8,
    /// Seat that goes first this round.
    pub first: u8,
    /// Turns taken so far this round, across all players.
    pub turn: u16,
    pub phase: Phase,
    pub stage: TurnStage,
    pub(crate) frames: ArrayVec<Frame, 32>,
    pub(crate) pending: Option<Decision>,
    /// Foods gained from the feeder by the current gain-food action (for pink powers).
    pub gained_mask: u8,
    /// The first egg laid by the current "all players lay" power, which the extra egg must avoid.
    pub first_laid: Option<crate::decision::Slot>,
    /// Face-up cards being drafted, and bonus cards being chosen from.
    pub draft_pool: ArrayVec<u8, 6>,
    pub bonus_pool: ArrayVec<u8, 2>,
    /// Number of chance events (deck draws, dice rolls) so far. Lets a search tell where chance enters.
    pub chance_count: u32,
    /// When set, the random generator is reseeded from this at the start of every turn, so a "world" plays out
    /// the same way whatever the players did in earlier turns.
    pub world_seed: Option<u64>,
    /// Recorded events, when logging is on (see `crate::log`).
    pub log: crate::log::EventLog,
    pub rng: Rng,
}

impl Game {
    /// A game after the deal and before anyone has chosen what to keep.
    pub fn new(num_players: usize, goal_board: GoalBoard, seed: u64) -> Game {
        assert!((2..=MAX_PLAYERS).contains(&num_players), "2 to 5 players");
        let mut rng = Rng::new(seed);

        let mut deck: ArrayVec<u8, NUM_BIRDS> = (0..NUM_BIRDS as u8).collect();
        rng.shuffle(&mut deck);
        let mut tiles: Vec<usize> = (0..GOAL_TILES.len()).collect();
        rng.shuffle(&mut tiles);
        let goals = [0, 1, 2, 3].map(|i| {
            let (front, back) = GOAL_TILES[tiles[i]];
            if rng.below(2) == 0 { front } else { back }
        });
        let mut bonus_deck: ArrayVec<u8, 26> = (0..BONUS_CARDS.len() as u8).collect();
        rng.shuffle(&mut bonus_deck);

        let mut game = Game {
            players: ArrayVec::new(),
            deck,
            discard: ArrayVec::new(),
            tray: ArrayVec::new(),
            bonus_deck,
            bonus_discard: ArrayVec::new(),
            feeder: ArrayVec::new(),
            goals,
            goal_board,
            round: 1,
            first: 0,
            turn: 0,
            phase: Phase::Setup { seat: 0 },
            stage: TurnStage::Start,
            frames: ArrayVec::new(),
            pending: None,
            gained_mask: 0,
            first_laid: None,
            draft_pool: ArrayVec::new(),
            bonus_pool: ArrayVec::new(),
            chance_count: 0,
            log: Default::default(),
            world_seed: None,
            rng,
        };
        game.refill_tray();
        game.reset_feeder();
        for _ in 0..num_players {
            let mut player = Player {
                food: [1; 5],
                actions_left: 8,
                ..Default::default()
            };
            for _ in 0..5 {
                let card = game.draw_from_deck();
                player.hand.insert(card);
            }
            for _ in 0..2 {
                let card = game.draw_bonus();
                player.bonus.push(card);
            }
            game.players.push(player);
        }
        game
    }

    pub fn num_players(&self) -> usize {
        self.players.len()
    }

    /// The seat whose turn it is.
    pub fn current(&self) -> usize {
        (self.first as usize + self.turn as usize) % self.players.len()
    }

    pub fn is_over(&self) -> bool {
        self.phase == Phase::Over
    }

    pub fn pending(&self) -> Option<&Decision> {
        self.pending.as_ref()
    }

    pub fn draw_from_deck(&mut self) -> u8 {
        self.chance_count += 1;
        if self.deck.is_empty() {
            self.deck.extend(self.discard.drain(..));
            self.rng.shuffle(&mut self.deck);
        }
        self.deck.pop().expect("bird deck and discard pile are both empty")
    }

    pub fn can_draw_from_deck(&self) -> bool {
        !self.deck.is_empty() || !self.discard.is_empty()
    }

    pub fn draw_bonus(&mut self) -> u8 {
        self.chance_count += 1;
        if self.bonus_deck.is_empty() {
            self.bonus_deck.extend(self.bonus_discard.drain(..));
            self.rng.shuffle(&mut self.bonus_deck);
        }
        self.bonus_deck
            .pop()
            .expect("bonus deck and discard pile are both empty")
    }

    pub fn refill_tray(&mut self) {
        while self.tray.len() < 3 && self.can_draw_from_deck() {
            let card = self.draw_from_deck();
            self.tray.push(card);
        }
    }

    pub fn reset_feeder(&mut self) {
        self.chance_count += 1;
        self.feeder.clear();
        for _ in 0..5 {
            let face = FoodDie::ALL[self.rng.below(6)];
            self.feeder.push(face);
        }
    }

    /// A hash of everything that can affect play, ignoring the order of the deck and of interchangeable items.
    /// Equal positions (for example the same eggs laid in a different order) have equal fingerprints.
    pub fn fingerprint(&self) -> u64 {
        use std::hash::{Hash, Hasher};
        let mut h = std::collections::hash_map::DefaultHasher::new();
        for p in &self.players {
            (
                p.food,
                p.hand,
                &p.bonus,
                p.actions_left,
                &p.goal_points,
                p.end_of_turn_discards,
            )
                .hash(&mut h);
            for row in &p.board.rows {
                row.as_slice().hash(&mut h);
            }
        }
        let mut tray = self.tray.clone();
        tray.sort();
        let mut feeder = self.feeder.clone();
        feeder.sort();
        (
            &tray,
            &feeder,
            self.deck.len(),
            self.discard.len(),
            self.round,
            self.turn,
            self.phase,
        )
            .hash(&mut h);
        (
            self.stage,
            self.gained_mask,
            self.first_laid,
            &self.draft_pool,
            &self.bonus_pool,
        )
            .hash(&mut h);
        self.frames.as_slice().hash(&mut h);
        self.pending.hash(&mut h);
        h.finish()
    }

    /// Final scores by seat (only meaningful once the game is over).
    pub fn scores(&self) -> ArrayVec<u32, MAX_PLAYERS> {
        self.players
            .iter()
            .map(|p| {
                let bonus: Vec<usize> = p.bonus.iter().map(|&b| b as usize).collect();
                let goals = p.goal_points.iter().map(|&g| g as u32).sum();
                crate::score::final_score(&p.board, &bonus, p.hand.len(), goals)
            })
            .collect()
    }

    /// Every food type this player holds, in canonical order.
    pub fn distinct_foods(food: &[u8; 5]) -> impl Iterator<Item = Food> + '_ {
        Food::ALL.into_iter().filter(|&f| food[f as usize] > 0)
    }
}
