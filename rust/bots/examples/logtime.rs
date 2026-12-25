use std::time::Instant;
use wingspan_bots::mcts::{Config, Rollout, search};
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;
fn main() {
    let config = Config {
        rollout: Rollout::Game,
        iterations: 300,
        ..Config::default()
    };
    for logging in [false, true] {
        let mut game = Game::start(2, GoalBoard::Green, 3);
        if logging {
            game.enable_log();
        }
        for _ in 0..12 {
            game.apply(0);
        }
        let start = Instant::now();
        search(&game, &config, 1);
        println!("logging {logging}: {:?}", start.elapsed());
    }
}
