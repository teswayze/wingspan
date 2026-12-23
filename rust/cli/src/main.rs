//! Play a game in the terminal against the MCTS bot.
//!
//! `cargo run --release -p wingspan-cli -- [--players N] [--board green|blue] [--iterations N]
//! [--rollout none|turn|round|game] [--worlds N] [--seat S] [--opponent mcts|random] [--seed N]`

use std::io::{self, BufRead, Write};

use wingspan_bots::Bot;
use wingspan_bots::mcts::{Config, MctsBot, Rollout};
use wingspan_core::cards::{BIRDS, BONUS_CARDS};
use wingspan_core::decision::{Action, Choice, Decision, FoodDie, Prompt};
use wingspan_core::rng::Rng;
use wingspan_core::score::{GoalBoard, goal_count};
use wingspan_core::state::Game;
use wingspan_core::types::{Food, Habitat};

fn food_name(f: Food) -> &'static str {
    ["worm", "seed", "fruit", "fish", "mouse"][f as usize]
}

fn habitat_name(h: Habitat) -> &'static str {
    ["forest", "grassland", "wetlands"][h as usize]
}

fn die_name(d: FoodDie) -> &'static str {
    ["worm", "seed", "fruit", "fish", "mouse", "worm/seed"][d as usize]
}

fn bird(card: u8) -> String {
    let b = &BIRDS[card as usize];
    format!("{} ({} pts, nest {:?} {})", b.name, b.points, b.nest, b.nest_size)
}

fn foods(food: &[u8; 5]) -> String {
    let parts: Vec<String> = Food::ALL
        .iter()
        .filter(|&&f| food[f as usize] > 0)
        .map(|&f| format!("{}x{}", food[f as usize], food_name(f)))
        .collect();
    if parts.is_empty() {
        "none".into()
    } else {
        parts.join(" ")
    }
}

fn board(game: &Game, seat: usize) -> String {
    let mut out = String::new();
    for h in Habitat::ALL {
        out += &format!("    {:<9}", habitat_name(h));
        let row = game.players[seat].board.row(h);
        if row.is_empty() {
            out += " (empty)";
        }
        for b in row {
            out += &format!(
                " [{} e{} c{} t{}]",
                BIRDS[b.card as usize].name, b.eggs, b.cached, b.tucked
            );
        }
        out += "\n";
    }
    out
}

fn show_state(game: &Game, me: usize) {
    println!("\n=== Round {} (turn {}) ===", game.round, game.turn);
    println!(
        "Goal: {:?}  (you have {})",
        game.goals[game.round as usize - 1],
        goal_count(game.goals[game.round as usize - 1], &game.players[me].board)
    );
    println!(
        "Feeder: {}",
        game.feeder.iter().map(|&d| die_name(d)).collect::<Vec<_>>().join(", ")
    );
    println!(
        "Tray: {}",
        game.tray
            .iter()
            .map(|&c| BIRDS[c as usize].name)
            .collect::<Vec<_>>()
            .join(", ")
    );
    for seat in 0..game.players.len() {
        let p = &game.players[seat];
        if seat == me {
            println!(
                "You: food {}  hand {} cards  actions left {}",
                foods(&p.food),
                p.hand.len(),
                p.actions_left
            );
            println!("  hand: {}", p.hand.iter().map(bird).collect::<Vec<_>>().join("; "));
            println!(
                "  bonus: {}",
                p.bonus
                    .iter()
                    .map(|&b| BONUS_CARDS[b as usize].name)
                    .collect::<Vec<_>>()
                    .join(", ")
            );
        } else if matches!(game.phase, wingspan_core::state::Phase::Setup { .. }) {
            // Starting discards are secret until everyone has made them.
            println!("Player {seat}: choosing a starting hand");
        } else {
            println!(
                "Player {}: food {}  hand {}  actions left {}",
                seat,
                foods(&p.food),
                p.hand.len(),
                p.actions_left
            );
        }
        print!("{}", board(game, seat));
    }
}

fn prompt_text(game: &Game, d: &Decision) -> String {
    let p = &game.players[d.player as usize];
    let _ = p;
    match d.prompt {
        Prompt::SetupDiscard => "Discard down to 5 food + birds and 1 bonus card".into(),
        Prompt::ChooseAction => "Choose an action".into(),
        Prompt::ChooseBirdToPlay => "Choose a bird to play".into(),
        Prompt::ChooseHabitat(c) => format!("Where to play {}?", BIRDS[c as usize].name),
        Prompt::PayFood { left } => format!("Choose a food to pay ({left} left)"),
        Prompt::DiscardEggFrom => "Discard an egg from which bird?".into(),
        Prompt::ResetFeeder(f) => format!("All dice show {}. Reset the feeder?", die_name(f)),
        Prompt::FeederDie => "Choose a die from the feeder".into(),
        Prompt::DieFace(_) => "Choose a food from the die".into(),
        Prompt::DiscardBirdForFood => "Discard a bird card for an extra food?".into(),
        Prompt::DiscardFoodForEgg => "Discard a food to lay an extra egg?".into(),
        Prompt::DiscardEggForCard => "Discard an egg to draw an extra card?".into(),
        Prompt::DiscardBird => "Choose a bird card to discard".into(),
        Prompt::DiscardFood => "Choose a food to discard".into(),
        Prompt::TuckBird => "Choose a bird card to tuck".into(),
        Prompt::LayEggOn => "Lay an egg on which bird?".into(),
        Prompt::CardSource => "Draw from the tray or the deck?".into(),
        Prompt::Activate(c) => format!(
            "Activate {}'s power? ({:?})",
            BIRDS[c as usize].name, BIRDS[c as usize].power
        ),
        Prompt::CacheGained(f) => format!("Cache the {} on this bird instead of keeping it?", food_name(f)),
        Prompt::GainFromSupply => "Choose a food from the supply".into(),
        Prompt::TradeAway => "Choose a food to trade away".into(),
        Prompt::TradeFor => "Choose a food to take".into(),
        Prompt::ResetInsteadOfTakeAll(f) => {
            format!("All dice show {}. Reset instead of taking them all?", food_name(f))
        }
        Prompt::ChooseFirstEater => "Which player takes food first?".into(),
        Prompt::MoveTo(c) => format!("Move {} to which habitat?", BIRDS[c as usize].name),
        Prompt::RepeatPower => "Repeat which bird's power?".into(),
        Prompt::DraftPick => "Pick a bird card to keep".into(),
        Prompt::KeepBonus => "Choose a bonus card to keep".into(),
    }
}

fn choice_text(game: &Game, seat: usize, c: Choice) -> String {
    match c {
        Choice::Action(a) => match a {
            Action::PlayBird => "Play a bird",
            Action::GainFood => "Gain food",
            Action::LayEggs => "Lay eggs",
            Action::DrawCards => "Draw bird cards",
        }
        .into(),
        Choice::Bird(card) => bird(card),
        Choice::Bonus(b) => BONUS_CARDS[b as usize].name.into(),
        Choice::Food(f) => food_name(f).into(),
        Choice::Habitat(h) => habitat_name(h).into(),
        Choice::Yes => "yes".into(),
        Choice::No => "no".into(),
        Choice::Die(d) => die_name(d).into(),
        Choice::Slot(s) => {
            let b = &game.players[seat].board.row(s.habitat)[s.index as usize];
            format!(
                "{} in {} (eggs {})",
                BIRDS[b.card as usize].name,
                habitat_name(s.habitat),
                b.eggs
            )
        }
        Choice::Deck => "top of the deck".into(),
        Choice::Player(p) => format!("player {p}"),
    }
}

struct Options {
    players: usize,
    board: GoalBoard,
    iterations: usize,
    rollout: Rollout,
    worlds: usize,
    seat: usize,
    random_opponents: bool,
    seed: u64,
}

fn parse_options() -> Result<Options, String> {
    let mut o = Options {
        players: 2,
        board: GoalBoard::Green,
        iterations: 1000,
        rollout: Rollout::Game,
        worlds: 100,
        seat: 0,
        random_opponents: false,
        seed: std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(1, |d| d.as_nanos() as u64),
    };
    let mut args = std::env::args().skip(1);
    while let Some(flag) = args.next() {
        let mut value = || args.next().ok_or(format!("{flag} needs a value"));
        let number = |v: String| v.parse::<usize>().map_err(|_| format!("{flag}: `{v}` is not a number"));
        match flag.as_str() {
            "--players" => o.players = number(value()?)?,
            "--iterations" => o.iterations = number(value()?)?,
            "--worlds" => o.worlds = number(value()?)?,
            "--seat" => o.seat = number(value()?)?,
            "--seed" => o.seed = number(value()?)? as u64,
            "--board" => {
                o.board = match value()?.as_str() {
                    "green" => GoalBoard::Green,
                    "blue" => GoalBoard::Blue,
                    v => return Err(format!("--board: `{v}` is not green or blue")),
                }
            }
            "--rollout" => {
                o.rollout = match value()?.as_str() {
                    "none" => Rollout::None,
                    "turn" => Rollout::Turn,
                    "round" => Rollout::Round,
                    "game" => Rollout::Game,
                    v => return Err(format!("--rollout: `{v}` is not none, turn, round or game")),
                }
            }
            "--opponent" => {
                o.random_opponents = match value()?.as_str() {
                    "mcts" => false,
                    "random" => true,
                    v => return Err(format!("--opponent: `{v}` is not mcts or random")),
                }
            }
            _ => return Err(format!("unknown option `{flag}`")),
        }
    }
    if !(2..=5).contains(&o.players) {
        return Err("--players must be 2 to 5".into());
    }
    if o.seat >= o.players {
        return Err(format!("--seat must be 0 to {}", o.players - 1));
    }
    Ok(o)
}

fn main() {
    let o = match parse_options() {
        Ok(o) => o,
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(2);
        }
    };
    let me = o.seat;
    let mut game = Game::start(o.players, o.board, o.seed);
    let config = Config {
        rollout: o.rollout,
        iterations: o.iterations,
        min_worlds: o.worlds,
        ..Config::default()
    };
    let mut bots: Vec<Option<MctsBot>> = (0..o.players)
        .map(|s| (s != me && !o.random_opponents).then(|| MctsBot::new(config.clone(), o.seed ^ (s as u64 + 1))))
        .collect();
    let mut random = Rng::new(o.seed ^ 0xB075);
    println!("Seed {} (replay the deal with --seed {}).", o.seed, o.seed);
    let stdin = io::stdin();
    let mut lines = stdin.lock().lines();
    let mut last_round = 0;
    while let Some(d) = game.pending() {
        let d = d.clone();
        let index = if d.player as usize == me {
            if game.round != last_round || d.prompt == Prompt::ChooseAction {
                show_state(&game, me);
                last_round = game.round;
            }
            println!("\n{}", prompt_text(&game, &d));
            for (i, &c) in d.options.iter().enumerate() {
                println!("  {}. {}", i + 1, choice_text(&game, me, c));
            }
            loop {
                print!("> ");
                io::stdout().flush().ok();
                let Some(Ok(line)) = lines.next() else { return };
                match line.trim().parse::<usize>() {
                    Ok(n) if (1..=d.options.len()).contains(&n) => break n - 1,
                    _ => println!("Enter a number from 1 to {}", d.options.len()),
                }
            }
        } else {
            let index = match bots[d.player as usize].as_mut() {
                Some(bot) => bot.decide(&game),
                None => random.below(d.options.len()),
            };
            if d.prompt == Prompt::ChooseAction {
                println!(
                    "\nPlayer {} chooses: {}",
                    d.player,
                    choice_text(&game, d.player as usize, d.options[index])
                );
            }
            index
        };
        game.apply(index);
    }
    println!("\n=== Game over ===");
    for (seat, score) in game.scores().iter().enumerate() {
        println!("Player {seat}{}: {score}", if seat == me { " (you)" } else { "" });
    }
}
