//! `cargo run --release -p wingspan-bots --example tournament -- [games per pairing] [iterations]`:
//! two-player round robin between random play and MCTS with each kind of rollout, seats swapped every game.

use std::time::Instant;

use wingspan_bots::mcts::{Config, MctsBot, Rollout};
use wingspan_bots::random::RandomBot;
use wingspan_bots::{Bot, play_out};
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;

const NAMES: [&str; 6] = ["random", "no-rollout", "turn", "round", "game", "game-flat"];

fn make(kind: usize, iterations: usize, seed: u64) -> Box<dyn Bot> {
    let rollout = match kind {
        0 => return Box::new(RandomBot::new(seed)),
        1 => Rollout::None,
        2 => Rollout::Turn,
        3 => Rollout::Round,
        _ => Rollout::Game,
    };
    let shared_tree = kind != 5;
    Box::new(MctsBot::new(
        Config {
            rollout,
            shared_tree,
            iterations,
            ..Config::default()
        },
        seed,
    ))
}

fn main() {
    let args: Vec<usize> = std::env::args().skip(1).filter_map(|a| a.parse().ok()).collect();
    let games = args.first().copied().unwrap_or(20);
    let iterations = args.get(1).copied().unwrap_or(1000);
    let only: Option<(usize, usize)> = args.get(2).copied().zip(args.get(3).copied());
    let mut points = [0.0f64; 6];
    let mut scored = [0.0f64; 6];
    let mut played = [0usize; 6];
    for a in 0..6 {
        for b in a + 1..6 {
            if only.is_some_and(|p| p != (a, b)) {
                continue;
            }
            let start = Instant::now();
            // Two threads, one per seating (games alternate seats, so each thread handles one parity).
            let play = |parity: usize| {
                let (mut wa, mut sa, mut sb) = (0.0, 0.0, 0.0);
                for g in (parity..games).step_by(2) {
                    let swap = g % 2 == 1;
                    let mut game = Game::start(2, GoalBoard::Green, 5000 + g as u64);
                    let (first, second) = if swap { (b, a) } else { (a, b) };
                    let mut bots = vec![
                        make(first, iterations, g as u64 * 2),
                        make(second, iterations, g as u64 * 2 + 1),
                    ];
                    play_out(&mut game, &mut bots);
                    let sc = game.scores();
                    let (x, y) = if swap { (sc[1], sc[0]) } else { (sc[0], sc[1]) };
                    wa += match x.cmp(&y) {
                        std::cmp::Ordering::Greater => 1.0,
                        std::cmp::Ordering::Equal => 0.5,
                        std::cmp::Ordering::Less => 0.0,
                    };
                    sa += x as f64;
                    sb += y as f64;
                }
                (wa, sa, sb)
            };
            let (r0, r1) = std::thread::scope(|sc| {
                let h = sc.spawn(|| play(1));
                let r0 = play(0);
                (r0, h.join().unwrap())
            });
            let (wa, sa, sb) = (r0.0 + r1.0, r0.1 + r1.1, r0.2 + r1.2);
            let n = games as f64;
            println!(
                "{:>10} vs {:<10} {:>4.1}-{:<4.1}  mean score {:.1} vs {:.1}  ({:.0?})",
                NAMES[a],
                NAMES[b],
                wa,
                n - wa,
                sa / n,
                sb / n,
                start.elapsed()
            );
            points[a] += wa;
            points[b] += n - wa;
            scored[a] += sa;
            scored[b] += sb;
            played[a] += games;
            played[b] += games;
        }
    }
    println!();
    for k in 0..6 {
        if played[k] > 0 {
            println!(
                "{:<10} {:>5.1}/{} wins  mean score {:.1}",
                NAMES[k],
                points[k],
                played[k],
                scored[k] / played[k] as f64
            );
        }
    }
}
