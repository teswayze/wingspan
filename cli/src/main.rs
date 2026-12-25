//! Play a game in the terminal against the MCTS bot.
//!
//! `cargo run --release -p wingspan-cli -- [--players N] [--board green|blue] [--iterations N]
//! [--rollout none|turn|round|game] [--worlds N] [--width N] [--seat S] [--opponent mcts|random] [--seed N]`

use std::io::{self, BufRead, Write};

mod events;
mod render;
mod views;

use wingspan_bots::Bot;
use wingspan_bots::mcts::{Config, MctsBot, Rollout};
use wingspan_core::cards::{BIRDS, BONUS_CARDS};
use wingspan_core::decision::{Action, Choice, Decision, FoodDie, Prompt};
use wingspan_core::rng::Rng;
use wingspan_core::score::GoalBoard;
use wingspan_core::state::Game;
use wingspan_core::types::{Food, Habitat};

fn food_name(f: Food) -> &'static str {
    ["worm", "seed", "fruit", "fish", "mouse"][f as usize]
}

fn habitat_name(h: Habitat) -> &'static str {
    ["forest", "grassland", "wetlands"][h as usize]
}

pub(crate) fn die_name(d: FoodDie) -> &'static str {
    ["worm", "seed", "fruit", "fish", "mouse", "worm/seed"][d as usize]
}

fn bird(card: u8) -> String {
    let b = &BIRDS[card as usize];
    format!("{} ({} pts, nest {:?} {})", b.name, b.points, b.nest, b.nest_size)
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
        Prompt::Activate(c) => format!("Activate {}'s power?", BIRDS[c as usize].name),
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
            let card = &BIRDS[b.card as usize];
            format!(
                "{} in {} (eggs {}/{}, {} nest)",
                card.name,
                habitat_name(s.habitat),
                b.eggs,
                card.nest_size,
                render::nest_upper(card.nest).to_lowercase()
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
    width: usize,
}

/// The terminal's width in columns: asked of the terminal itself, else `COLUMNS`, else room for five cards a row.
fn terminal_width() -> usize {
    let asked = std::process::Command::new("sh")
        .args(["-c", "stty size < /dev/tty 2>/dev/null"])
        .output()
        .ok()
        .and_then(|out| String::from_utf8(out.stdout).ok())
        .and_then(|text| text.split_whitespace().nth(1)?.parse().ok());
    asked
        .or_else(|| std::env::var("COLUMNS").ok().and_then(|c| c.parse().ok()))
        .filter(|&w| w > 0)
        .unwrap_or(5 * render::CARD_WIDTH + 4 * 2)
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
        width: terminal_width(),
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
            "--width" => o.width = number(value()?)?,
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
    game.enable_log();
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
    let width = o.width;
    while let Some(d) = game.pending() {
        let d = d.clone();
        let index = if d.player as usize == me {
            if game.round != last_round || d.prompt == Prompt::ChooseAction {
                if matches!(game.phase, wingspan_core::state::Phase::Playing) {
                    print!("{}", views::status(&game, me));
                }
                last_round = game.round;
            }
            show_decision(&game, &d, me, width);
            loop {
                print!("> ");
                io::stdout().flush().ok();
                let Some(Ok(line)) = lines.next() else { return };
                let line = line.trim();
                if let Ok(n) = line.parse::<usize>() {
                    if (1..=d.options.len()).contains(&n) {
                        break n - 1;
                    }
                    println!("Enter a number from 1 to {}, or type 'help'", d.options.len());
                    continue;
                }
                let (command, argument) = line.split_once(' ').unwrap_or((line, ""));
                if command.eq_ignore_ascii_case("engine") {
                    ask_engine(&game, &d, &config, o.seed);
                } else if command.eq_ignore_ascii_case("prompt") {
                    show_decision(&game, &d, me, width);
                } else if !run_command(&game, me, width, command, argument) {
                    println!("Enter the number of your choice, or type 'help' for the other commands");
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
        let was_setup = d.prompt == Prompt::SetupDiscard;
        game.apply(index);
        events::print_log(&mut game, me);
        if was_setup
            && game
                .pending()
                .is_none_or(|n| n.prompt != Prompt::SetupDiscard || n.player != d.player)
        {
            println!("  {} chose a starting hand", views::player_name(d.player as usize, me));
        }
    }
    println!("\n=== Game over ===");
    println!("{}", events::final_scores(&game, me));
    println!("Final scores:");
    for (seat, score) in game.scores().iter().enumerate() {
        println!("  {}: {score}", views::player_name(seat, me));
    }
    println!("\nLook around with the commands below (type 'quit' to exit).\n{HELP_AFTER}");
    loop {
        print!("> ");
        io::stdout().flush().ok();
        let Some(Ok(line)) = lines.next() else { return };
        let line = line.trim();
        let (command, argument) = line.split_once(' ').unwrap_or((line, ""));
        if matches!(command.to_lowercase().as_str(), "quit" | "exit" | "q") {
            return;
        }
        if command.eq_ignore_ascii_case("scores") {
            println!("{}", events::final_scores(&game, me));
        } else if !run_command(&game, me, width, command, argument) {
            println!("Unknown command; type 'help'");
        }
    }
}

/// The commands that only look at the game. Returns false if `command` is not one of them.
fn run_command(game: &Game, me: usize, width: usize, command: &str, argument: &str) -> bool {
    match command.to_lowercase().as_str() {
        "help" => println!("{HELP}"),
        "common" => println!("{}", views::common(game, width)),
        "resource" | "resources" => println!("{}", views::resources(game, me)),
        "hand" => println!("{}", views::hand(game, me, width)),
        "discard" => println!("{}", views::discard(game, width)),
        "board" => match views::find_seat(game, me, argument) {
            Ok(seat) => println!("{}", views::board(game, me, seat, width)),
            Err(e) => println!("{e}"),
        },
        _ => return false,
    }
    true
}

const HELP_AFTER: &str = "\tscores: the itemised final scores again
\tcommon, resource, board [player], hand, discard, help: as during the game
\tquit: exit";

const HELP: &str = "Available commands:
\tcommon: Show the bird tray, birdfeeder, and end of round goals
\tresource: See what resources all players have, including yourself
\tboard: Look at your own board
\tboard <player>: Look at another player's board (a seat number, or 'opp' with two players)
\thand: Look at your bird cards and bonus cards
\tdiscard: See the discard pile
\tengine: Ask the search how each option looks. Takes a while
\tprompt: Show the decision prompt and options again
\thelp: Show this message";

/// Print the prompt, the numbered options, and a drawing of any cards among the options.
fn show_decision(game: &Game, d: &Decision, me: usize, width: usize) {
    println!("\n{}", prompt_text(game, d));
    let mut birds = vec![];
    let mut bonuses = vec![];
    for (i, &c) in d.options.iter().enumerate() {
        println!("  {}. {}", i + 1, choice_text(game, me, c));
        match c {
            Choice::Bird(card) => birds.push(card),
            Choice::Bonus(card) => bonuses.push(card),
            _ => {}
        }
    }
    if let Prompt::Activate(card) | Prompt::ChooseHabitat(card) | Prompt::MoveTo(card) = d.prompt {
        birds.push(card);
    }
    if !birds.is_empty() {
        println!("\n{}", render::bird_cards(&birds, width));
    }
    for card in bonuses {
        println!("{}", render::bonus_card(card, Some(&game.players[me])));
    }
    println!("\nEnter the number corresponding to your choice, or type 'help' for more options");
}

/// Search the position and print what each first option is worth: the expected final score margin over the best
/// opponent, taking the best sequence of your own decisions that starts with it.
fn ask_engine(game: &Game, d: &Decision, config: &Config, seed: u64) {
    if d.options.len() < 2 {
        println!("There is nothing to decide between.");
        return;
    }
    println!(
        "Thinking ({} iterations in each of at least {} worlds)...",
        config.iterations, config.min_worlds
    );
    let result = wingspan_bots::mcts::search(game, config, seed ^ 0xE61E ^ game.turn as u64);
    // The search compares whole clumps of your own decisions (a bird, where it goes, how it is paid for), not
    // single answers. For each answer to this decision, show the best clump that starts with it.
    let sampled = result.clumps_found > result.options.len();
    println!("Search (expected final margin over the best opponent; best line for each option):");
    for (n, &c) in d.options.iter().enumerate() {
        let best = result
            .options
            .iter()
            .enumerate()
            .filter(|(_, o)| o.sequence[0] == n)
            .max_by(|a, b| a.1.value.total_cmp(&b.1.value));
        let name = choice_text(game, d.player as usize, c);
        let Some((k, option)) = best else {
            let why = if sampled {
                "not searched (cut by the sample)"
            } else {
                "no separate line (the same position is reached by taking its options in another order)"
            };
            println!("  {}. {name}: {why}", n + 1);
            continue;
        };
        let mut replay = game.clone();
        let mut steps = vec![];
        for &i in &option.sequence {
            let step = replay.pending().expect("a decision is pending");
            steps.push(choice_text(&replay, step.player as usize, step.options[i]));
            replay.apply(i);
        }
        let then = if steps.len() > 1 {
            format!("  then {}", steps[1..].join(" > "))
        } else {
            String::new()
        };
        println!(
            "{} {}. {name}: {:+.1}{then}",
            if k == result.best { "*" } else { " " },
            n + 1,
            option.value
        );
    }
    let top = result.options[result.best].sequence[0];
    println!("The search would choose {}.", top + 1);
}
