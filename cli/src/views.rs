//! Text views of the game for the human player. Each returns a string and never prints.

use wingspan_core::cards::BIRDS;
use wingspan_core::score::{GoalBoard, goal_count};
use wingspan_core::state::{Game, Phase};
use wingspan_core::types::{Food, Habitat};

use crate::render::{bird_card, bird_cards, bonus_card, goal_text, habitat_upper, side_by_side};

fn heading(text: &str) -> String {
    format!("== {text} {}", "=".repeat(60usize.saturating_sub(text.len() + 4)))
}

pub fn food_name(f: Food) -> &'static str {
    ["worm", "seed", "fruit", "fish", "mouse"][f as usize]
}

pub fn food_summary(food: &[u8; 5]) -> String {
    let parts: Vec<String> = Food::ALL
        .iter()
        .filter(|&&f| food[f as usize] > 0)
        .map(|&f| format!("{} {}", food_name(f), food[f as usize]))
        .collect();
    if parts.is_empty() {
        "none".into()
    } else {
        parts.join(", ")
    }
}

pub fn player_name(seat: usize, me: usize) -> String {
    if seat == me {
        "You".into()
    } else {
        format!("Player {seat}")
    }
}

fn setting_up(game: &Game) -> bool {
    matches!(game.phase, Phase::Setup { .. })
}

pub fn common(game: &Game, width: usize) -> String {
    let dice: Vec<&str> = game.feeder.iter().map(|&d| crate::die_name(d)).collect();
    let rules = match game.goal_board {
        GoalBoard::Blue => "casual board: 1 point per item, up to 5",
        GoalBoard::Green => "competitive board: points for 1st, 2nd and 3rd place",
    };
    let mut lines = vec![
        heading("Bird tray"),
        bird_cards(&game.tray, width),
        String::new(),
        heading("Birdfeeder"),
        if dice.is_empty() {
            "(empty)".into()
        } else {
            dice.join(", ")
        },
        String::new(),
        heading(&format!("End of round goals ({rules})")),
    ];
    for (i, &goal) in game.goals.iter().enumerate() {
        let round = i + 1;
        let marker = if round == game.round as usize { ">" } else { " " };
        let status = if round < game.round as usize { " (scored)" } else { "" };
        lines.push(format!("{marker} Round {round}: {}{status}", goal_text(goal)));
    }
    lines.join("\n")
}

pub fn resources(game: &Game, me: usize) -> String {
    let mut lines = vec![heading("Resources")];
    let order = std::iter::once(me).chain((0..game.players.len()).filter(|&s| s != me));
    for seat in order {
        let p = &game.players[seat];
        if seat != me && setting_up(game) {
            lines.push(format!("{}\n    (choosing a starting hand)", player_name(seat, me)));
            continue;
        }
        let goals = if p.goal_points.is_empty() {
            "0".to_string()
        } else {
            let parts: Vec<String> = p.goal_points.iter().map(|g| g.to_string()).collect();
            format!(
                "{} ({})",
                p.goal_points.iter().map(|&g| g as u32).sum::<u32>(),
                parts.join("+")
            )
        };
        let (b, bonus) = (p.hand.len(), p.bonus.len());
        lines.push(format!(
            "{}\n    Food: {}\n    Hand: {b} bird card{}, {bonus} bonus card{}\n    Actions left: {}    Goal points so far: {goals}\n    Eggs: {}    Cached: {}    Tucked: {}",
            player_name(seat, me),
            food_summary(&p.food),
            if b == 1 { "" } else { "s" },
            if bonus == 1 { "" } else { "s" },
            p.actions_left,
            p.board.eggs(),
            p.board.cached(),
            p.board.tucked(),
        ));
    }
    lines.join("\n")
}

/// Which seat a `board` argument means: nothing/"me" is you, a number is a seat, "player N" too.
pub fn find_seat(game: &Game, me: usize, query: &str) -> Result<usize, String> {
    let q = query.trim().to_lowercase();
    if matches!(q.as_str(), "" | "me" | "my" | "own" | "mine" | "self" | "you") {
        return Ok(me);
    }
    let digits = q.strip_prefix("player").unwrap_or(&q).trim();
    match digits.parse::<usize>() {
        Ok(s) if s < game.players.len() => Ok(s),
        _ if matches!(q.as_str(), "opp" | "opponent" | "bot") && game.players.len() == 2 => Ok(1 - me),
        _ => Err(format!(
            "No player called '{query}'. Players: {}",
            (0..game.players.len())
                .map(|s| player_name(s, me))
                .collect::<Vec<_>>()
                .join(", ")
        )),
    }
}

pub fn board(game: &Game, me: usize, seat: usize, width: usize) -> String {
    if seat != me && setting_up(game) {
        return format!("{} has not finished choosing a starting hand.", player_name(seat, me));
    }
    let b = &game.players[seat].board;
    let mut lines = vec![heading(&format!(
        "{} board ({} birds, {} eggs)",
        if seat == me {
            "Your".to_string()
        } else {
            player_name(seat, me)
        },
        b.num_birds(),
        b.eggs()
    ))];
    for h in Habitat::ALL {
        let row = b.row(h);
        lines.push(format!("\n{} ({}/5)", habitat_upper(h), row.len()));
        if row.is_empty() {
            lines.push("(empty)".into());
        } else {
            let cards: Vec<Vec<String>> = row.iter().map(|s| bird_card(s.card, Some(s))).collect();
            lines.push(side_by_side(&cards, 2, width));
        }
    }
    lines.join("\n")
}

pub fn hand(game: &Game, me: usize, width: usize) -> String {
    let p = &game.players[me];
    let cards: Vec<u8> = p.hand.iter().collect();
    let mut lines = vec![heading("Your bird cards"), bird_cards(&cards, width)];
    if !cards.is_empty() {
        let playable: Vec<&str> = cards
            .iter()
            .filter(|&&c| p.can_play(c))
            .map(|&c| BIRDS[c as usize].name)
            .collect();
        lines.push(format!(
            "Playable now: {}",
            if playable.is_empty() {
                "none".to_string()
            } else {
                playable.join(", ")
            }
        ));
    }
    lines.push(String::new());
    lines.push(heading("Your bonus cards"));
    if p.bonus.is_empty() {
        lines.push("(none)".into());
    } else {
        for &b in &p.bonus {
            lines.push(bonus_card(b, Some(p)));
        }
    }
    lines.join("\n")
}

pub fn discard(game: &Game, width: usize) -> String {
    let birds: Vec<u8> = game.discard.to_vec();
    let mut out = if birds.is_empty() {
        "No discarded birds".to_string()
    } else {
        format!("{} discarded birds\n{}", birds.len(), bird_cards(&birds, width))
    };
    if game.bonus_discard.is_empty() {
        out += "\nNo discarded bonus cards";
    } else {
        out += &format!("\n{} discarded bonus cards", game.bonus_discard.len());
        for &b in &game.bonus_discard {
            out += &bonus_card(b, None);
        }
    }
    out
}

/// A short status block shown when it is your turn to choose an action.
pub fn status(game: &Game, me: usize) -> String {
    let goal = game.goals[game.round as usize - 1];
    let mut out = format!(
        "\n=== Round {} of 4, turn {} ===\nGoal: {} (you have {})\nFeeder: {}\nTray: {}\n",
        game.round,
        game.turn,
        goal_text(goal),
        goal_count(goal, &game.players[me].board),
        game.feeder
            .iter()
            .map(|&d| crate::die_name(d))
            .collect::<Vec<_>>()
            .join(", "),
        game.tray
            .iter()
            .map(|&c| BIRDS[c as usize].name)
            .collect::<Vec<_>>()
            .join(", "),
    );
    for seat in 0..game.players.len() {
        let p = &game.players[seat];
        if seat != me && setting_up(game) {
            out += &format!("{}: choosing a starting hand\n", player_name(seat, me));
            continue;
        }
        out += &format!(
            "{}: food {}; {} bird{} in hand; {} on board, {} eggs; actions left {}\n",
            player_name(seat, me),
            food_summary(&p.food),
            p.hand.len(),
            if p.hand.len() == 1 { "" } else { "s" },
            p.board.num_birds(),
            p.board.eggs(),
            p.actions_left
        );
    }
    out
}
