//! A set of bird cards as a bitmask (hands are sets: every bird card exists once).

use crate::types::BirdMask;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub struct BirdSet(pub BirdMask);

impl BirdSet {
    pub fn contains(&self, card: u8) -> bool {
        self.0[card as usize / 64] >> (card % 64) & 1 == 1
    }

    pub fn insert(&mut self, card: u8) {
        self.0[card as usize / 64] |= 1 << (card % 64);
    }

    pub fn remove(&mut self, card: u8) {
        debug_assert!(self.contains(card));
        self.0[card as usize / 64] &= !(1 << (card % 64));
    }

    pub fn len(&self) -> usize {
        self.0.iter().map(|w| w.count_ones() as usize).sum()
    }

    pub fn is_empty(&self) -> bool {
        self.0 == [0; 3]
    }

    /// Cards in ascending order.
    pub fn iter(&self) -> impl Iterator<Item = u8> + '_ {
        (0..192u16).map(|c| c as u8).filter(|&c| self.contains(c))
    }
}
