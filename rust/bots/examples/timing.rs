//! `cargo run --release -p wingspan-bots --example timing -- [iterations] [seed]`: self-play with the default
//! search, printing how long each search took and how many root options (clumps) it had.

use std::time::Instant;

use wingspan_bots::mcts::{Config, Rollout, clumps, search};
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;

fn main() {
    let args: Vec<usize> = std::env::args().skip(1).filter_map(|a| a.parse().ok()).collect();
    let config = Config {
        rollout: Rollout::Game,
        iterations: args.first().copied().unwrap_or(1000),
        ..Config::default()
    };
    let mut game = Game::start(2, GoalBoard::Green, args.get(1).copied().unwrap_or(1) as u64);
    let mut plan: std::collections::VecDeque<usize> = Default::default();
    let mut at = (0, 0, 0);
    let mut n = 0;
    while let Some(d) = game.pending() {
        let me = d.player as usize;
        let now = (game.chance_count, game.round, game.turn);
        if now == at && !plan.is_empty() {
            let i = plan.pop_front().unwrap();
            game.apply(i);
            continue;
        }
        let start = Instant::now();
        let count = clumps(&game, me).len();
        let result = search(&game, &config, n);
        n += 1;
        println!(
            "round {} turn {:>2} seat {me}: {count:>5} clumps, {:>5.1?}",
            game.round,
            game.turn,
            start.elapsed()
        );
        let seq = &result.options[result.best].sequence;
        plan = seq[1..].iter().copied().collect();
        at = now;
        game.apply(seq[0]);
    }
}
