//! End-of-game scoring, bonus cards and end-of-round goals.

use crate::board::Board;
use crate::cards::{BIRDS, BONUS_CARDS};
use crate::types::{BonusRule, Habitat, NestType, mask_contains};

fn tier_points(count: u32, tiers: &[(u8, u8)]) -> u32 {
    tiers
        .iter()
        .filter(|&&(min, _)| count >= min as u32)
        .map(|&(_, pts)| pts as u32)
        .max()
        .unwrap_or(0)
}

/// Points a bonus card (an index into `BONUS_CARDS`) scores for a board and the bird cards left in hand.
pub fn bonus_points(card: usize, board: &Board, hand_size: usize) -> u32 {
    match BONUS_CARDS[card].rule {
        BonusRule::Count { birds, each } => {
            board.birds().filter(|b| mask_contains(&birds, b.card)).count() as u32 * each as u32
        }
        BonusRule::Tiered { birds, tiers } => tier_points(
            board.birds().filter(|b| mask_contains(&birds, b.card)).count() as u32,
            tiers,
        ),
        BonusRule::EggCountEach { min_eggs, each } => {
            board.birds().filter(|b| b.eggs >= min_eggs).count() as u32 * each as u32
        }
        BonusRule::EggCountTiered { min_eggs, tiers } => {
            tier_points(board.birds().filter(|b| b.eggs >= min_eggs).count() as u32, tiers)
        }
        BonusRule::Ecologist => 2 * board.rows.iter().map(|r| r.len()).min().unwrap() as u32,
        BonusRule::VisionaryLeader { tiers } => tier_points(hand_size as u32, tiers),
    }
}

/// One side of an end-of-round goal tile.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Goal {
    EggsInNestType(NestType),
    NestsOfTypeWithEgg(NestType),
    BirdsInHabitat(Habitat),
    EggsInHabitat(Habitat),
    TotalBirds,
    SetsOfEggsInEachHabitat,
}

/// The eight goal tiles as (front, back), in the same order as the Python implementation.
pub const GOAL_TILES: [(Goal, Goal); 8] = [
    (
        Goal::EggsInNestType(NestType::Platform),
        Goal::NestsOfTypeWithEgg(NestType::Platform),
    ),
    (
        Goal::EggsInNestType(NestType::Bowl),
        Goal::NestsOfTypeWithEgg(NestType::Bowl),
    ),
    (
        Goal::EggsInNestType(NestType::Cavity),
        Goal::NestsOfTypeWithEgg(NestType::Cavity),
    ),
    (
        Goal::EggsInNestType(NestType::Ground),
        Goal::NestsOfTypeWithEgg(NestType::Ground),
    ),
    (
        Goal::BirdsInHabitat(Habitat::Forest),
        Goal::EggsInHabitat(Habitat::Forest),
    ),
    (
        Goal::BirdsInHabitat(Habitat::Grassland),
        Goal::EggsInHabitat(Habitat::Grassland),
    ),
    (
        Goal::BirdsInHabitat(Habitat::Wetlands),
        Goal::EggsInHabitat(Habitat::Wetlands),
    ),
    (Goal::TotalBirds, Goal::SetsOfEggsInEachHabitat),
];

/// How much of the goal's item a board has.
pub fn goal_count(goal: Goal, board: &Board) -> u32 {
    let nest_of = |slot: &crate::types::BirdSlot| BIRDS[slot.card as usize].nest;
    match goal {
        Goal::EggsInNestType(t) => board
            .birds()
            .filter(|b| nest_of(b).counts_as(t))
            .map(|b| b.eggs as u32)
            .sum(),
        Goal::NestsOfTypeWithEgg(t) => board.birds().filter(|b| nest_of(b).counts_as(t) && b.eggs > 0).count() as u32,
        Goal::BirdsInHabitat(h) => board.row(h).len() as u32,
        Goal::EggsInHabitat(h) => board.row(h).iter().map(|b| b.eggs as u32).sum(),
        Goal::TotalBirds => board.num_birds() as u32,
        Goal::SetsOfEggsInEachHabitat => Habitat::ALL
            .iter()
            .map(|&h| board.row(h).iter().map(|b| b.eggs as u32).sum::<u32>())
            .min()
            .unwrap(),
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GoalBoard {
    Blue,
    Green,
}

/// Points each player earns from one goal, given each player's goal count (indexed by seat).
///
/// Blue: one point per item, at most 5 (to be audited against the rulebook). Green: placement points
/// `round + 3`, `round`, `round - 1`, then 0 (two players: `round + 3`, `round`); tied players split the
/// points of the places they occupy, rounded down; a count of 0 scores nothing. `round` is 1 to 4.
pub fn goal_points(board: GoalBoard, round: u8, counts: &[u32]) -> Vec<u32> {
    match board {
        GoalBoard::Blue => counts.iter().map(|&c| c.min(5)).collect(),
        GoalBoard::Green => {
            let r = round as u32;
            let mut places: Vec<u32> = if counts.len() == 2 {
                vec![r + 3, r]
            } else {
                vec![r + 3, r, r - 1]
            };
            places.resize(counts.len().max(places.len()), 0);
            let mut points = vec![0; counts.len()];
            let mut order: Vec<usize> = (0..counts.len()).collect();
            order.sort_by_key(|&i| std::cmp::Reverse(counts[i]));
            let mut next = 0;
            while next < order.len() {
                let count = counts[order[next]];
                let tied: Vec<usize> = order[next..]
                    .iter()
                    .copied()
                    .take_while(|&i| counts[i] == count)
                    .collect();
                if count > 0 {
                    let share = places[next..next + tied.len()].iter().sum::<u32>() / tied.len() as u32;
                    for &i in &tied {
                        points[i] = share;
                    }
                }
                next += tied.len();
            }
            points
        }
    }
}

/// A player's final score.
pub fn final_score(board: &Board, bonus_cards: &[usize], hand_size: usize, goal_points: u32) -> u32 {
    board.bird_points()
        + board.eggs()
        + board.cached()
        + board.tucked()
        + bonus_cards
            .iter()
            .map(|&c| bonus_points(c, board, hand_size))
            .sum::<u32>()
        + goal_points
}
