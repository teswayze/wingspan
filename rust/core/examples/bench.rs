//! Random-play speed: `cargo run --release --example bench`.
use std::time::Instant;
use wingspan_core::rng::Rng;
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;

fn main() {
    let n = 20_000u64;
    let start = Instant::now();
    let mut decisions = 0u64;
    let mut total = 0u64;
    for seed in 0..n {
        let mut game = Game::start(2, GoalBoard::Blue, seed);
        let mut rng = Rng::new(seed);
        while let Some(d) = game.pending() {
            let at = rng.below(d.options.len());
            game.apply(at);
            decisions += 1;
        }
        total += game.scores().iter().map(|&s| s as u64).sum::<u64>();
    }
    let elapsed = start.elapsed();
    println!(
        "{n} games in {elapsed:?}: {:.1} us/game, {:.0} ns/decision, {:.1} mean score",
        elapsed.as_micros() as f64 / n as f64,
        elapsed.as_nanos() as f64 / decisions as f64,
        total as f64 / (2 * n) as f64
    );
    let game = Game::start(2, GoalBoard::Blue, 1);
    let t = Instant::now();
    let mut keep = 0usize;
    for _ in 0..1_000_000 {
        let c = std::hint::black_box(&game).clone();
        keep += std::hint::black_box(&c).tray.len();
    }
    println!(
        "clone: {:.0} ns ({keep}), size {} bytes",
        t.elapsed().as_nanos() as f64 / 1e6,
        std::mem::size_of::<Game>()
    );
}
