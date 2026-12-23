//! `cargo run --release -p wingspan-bots --example arena -- [games] [iterations] [players]`:
//! the MCTS bot against random bots, seats rotated.

use std::time::Instant;

use wingspan_bots::mcts::{Config, MctsBot};
use wingspan_bots::random::RandomBot;
use wingspan_bots::{Bot, play_out};
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;

fn main() {
    let args: Vec<usize> = std::env::args().skip(1).filter_map(|a| a.parse().ok()).collect();
    let games = args.first().copied().unwrap_or(10);
    let iterations = args.get(1).copied().unwrap_or(100);
    let players = args.get(2).copied().unwrap_or(2);
    let config = Config {
        iterations,
        ..Config::default()
    };
    let (mut wins, mut mine, mut theirs) = (0.0, 0.0, 0.0);
    let start = Instant::now();
    for g in 0..games {
        let seat = g % players;
        let mut game = Game::start(players, GoalBoard::Green, 1000 + g as u64);
        let mut bots: Vec<Box<dyn Bot>> = (0..players)
            .map(|s| -> Box<dyn Bot> {
                if s == seat {
                    Box::new(MctsBot::new(config.clone(), g as u64))
                } else {
                    Box::new(RandomBot::new(7 * g as u64 + s as u64))
                }
            })
            .collect();
        play_out(&mut game, &mut bots);
        let scores = game.scores();
        let best_other = scores
            .iter()
            .enumerate()
            .filter(|&(s, _)| s != seat)
            .map(|(_, &x)| x)
            .max()
            .unwrap();
        wins += match scores[seat].cmp(&best_other) {
            std::cmp::Ordering::Greater => 1.0,
            std::cmp::Ordering::Equal => 0.5,
            std::cmp::Ordering::Less => 0.0,
        };
        mine += scores[seat] as f64;
        theirs += best_other as f64;
        println!(
            "game {g}: mcts {} vs best other {best_other}  ({:.1?} so far)",
            scores[seat],
            start.elapsed()
        );
    }
    println!(
        "MCTS wins {wins}/{games}; mean score {:.1} vs best random opponent {:.1}; {:.1?} per game",
        mine / games as f64,
        theirs / games as f64,
        start.elapsed() / games as u32
    );
}
