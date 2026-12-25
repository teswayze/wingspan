use wingspan_core::rng::Rng;
use wingspan_core::state::Game;

use crate::Bot;

/// Picks uniformly among the options.
pub struct RandomBot {
    rng: Rng,
}

impl RandomBot {
    pub fn new(seed: u64) -> RandomBot {
        RandomBot { rng: Rng::new(seed) }
    }
}

impl Bot for RandomBot {
    fn decide(&mut self, game: &Game) -> usize {
        self.rng
            .below(game.pending().expect("a decision is pending").options.len())
    }
}
