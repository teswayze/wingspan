//! A player's board: three habitat rows of up to five birds.

use arrayvec::ArrayVec;

use crate::cards::BIRDS;
use crate::types::{BirdSlot, Habitat};

pub const ROW_SIZE: usize = 5;

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Board {
    pub rows: [ArrayVec<BirdSlot, ROW_SIZE>; 3],
}

impl Board {
    pub fn row(&self, habitat: Habitat) -> &[BirdSlot] {
        &self.rows[habitat as usize]
    }

    pub fn birds(&self) -> impl Iterator<Item = &BirdSlot> {
        self.rows.iter().flatten()
    }

    pub fn num_birds(&self) -> usize {
        self.rows.iter().map(|r| r.len()).sum()
    }

    pub fn eggs(&self) -> u32 {
        self.birds().map(|b| b.eggs as u32).sum()
    }

    pub fn cached(&self) -> u32 {
        self.birds().map(|b| b.cached as u32).sum()
    }

    pub fn tucked(&self) -> u32 {
        self.birds().map(|b| b.tucked as u32).sum()
    }

    pub fn bird_points(&self) -> u32 {
        self.birds().map(|b| BIRDS[b.card as usize].points as u32).sum()
    }

    /// Whether a bird can be played in this habitat: a free slot and enough eggs for its column.
    pub fn can_play(&self, habitat: Habitat) -> bool {
        let eggs = self.eggs();
        match self.row(habitat).len() {
            0 => true,
            1 | 2 => eggs >= 1,
            3 | 4 => eggs >= 2,
            _ => false,
        }
    }

    /// Place a bird card at the right end of a row. Panics if the row is full.
    pub fn place(&mut self, habitat: Habitat, card: u8) {
        self.rows[habitat as usize].push(BirdSlot {
            card,
            ..Default::default()
        });
    }
}
