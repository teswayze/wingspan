//! Bots and search for the Wingspan engine.

pub mod mcts;
pub mod random;
pub mod world;

use wingspan_core::state::Game;

/// Something that answers the engine's pending decision with an index into its options.
pub trait Bot {
    fn decide(&mut self, game: &Game) -> usize;
}

/// Play `game` to the end, asking `bots[seat]` for every decision.
pub fn play_out(game: &mut Game, bots: &mut [Box<dyn Bot>]) {
    while let Some(decision) = game.pending() {
        let seat = decision.player as usize;
        let choice = bots[seat].decide(game);
        game.apply(choice);
    }
}
