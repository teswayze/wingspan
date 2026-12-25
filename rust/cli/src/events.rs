//! Telling the person what happened: the engine's event log as lines of text, and the final score breakdown.

use wingspan_core::cards::{BIRDS, BONUS_CARDS};
use wingspan_core::log::LogEvent;
use wingspan_core::score::bonus_points;
use wingspan_core::state::Game;

use crate::render::{goal_text, habitat_upper};
use crate::views::{food_name, player_name};

fn bird(card: u8) -> &'static str {
    BIRDS[card as usize].name
}

fn plural(n: u8, one: &str) -> String {
    format!("{n} {one}{}", if n == 1 { "" } else { "s" })
}

pub fn describe(e: &LogEvent, me: usize) -> String {
    let who = |p: u8| player_name(p as usize, me);
    match e {
        LogEvent::Played { player, card, habitat } => {
            format!("{} played {} in {}", who(*player), bird(*card), habitat_upper(*habitat))
        }
        LogEvent::Moved { player, card, to } => {
            format!("{} moved {} to {}", who(*player), bird(*card), habitat_upper(*to))
        }
        LogEvent::FoodGained { player, food, n } => format!("{} gained {n} {}", who(*player), food_name(*food)),
        LogEvent::FoodLost {
            player,
            food,
            n,
            paying,
        } => format!(
            "{} {} {n} {}",
            who(*player),
            if *paying { "paid" } else { "discarded" },
            food_name(*food)
        ),
        LogEvent::EggsLaid { player, card, n } => {
            format!("{} laid {} on {}", who(*player), plural(*n, "egg"), bird(*card))
        }
        LogEvent::EggsLost { player, card, n } => {
            format!("{} discarded {} from {}", who(*player), plural(*n, "egg"), bird(*card))
        }
        LogEvent::Cached { player, card, n } => {
            format!("{} cached {n} food on {}", who(*player), bird(*card))
        }
        LogEvent::Tucked { player, card, n } => {
            format!("{} tucked {} behind {}", who(*player), plural(*n, "card"), bird(*card))
        }
        LogEvent::DrewFromDeck { player, n } => {
            format!("{} drew {} from the deck", who(*player), plural(*n, "bird card"))
        }
        LogEvent::TookFromTray { player, card } => format!("{} took {} from the tray", who(*player), bird(*card)),
        LogEvent::Discarded { player, card } => format!("{} discarded {}", who(*player), bird(*card)),
        LogEvent::BonusDrawn { player, n } => format!("{} drew {}", who(*player), plural(*n, "bonus card")),
        LogEvent::BonusDiscarded { player, card } => {
            format!(
                "{} discarded the bonus card {}",
                who(*player),
                BONUS_CARDS[*card as usize].name
            )
        }
        LogEvent::FeederRolled { dice } => format!(
            "The birdfeeder was refilled: {}",
            dice.iter().map(|&d| crate::die_name(d)).collect::<Vec<_>>().join(", ")
        ),
        LogEvent::TrayRefilled { cards } => format!(
            "The tray was refilled with {}",
            cards.iter().map(|&c| bird(c)).collect::<Vec<_>>().join(", ")
        ),
        LogEvent::Activated { player, card } => format!("{} activated {}", who(*player), bird(*card)),
        LogEvent::Skipped { player, card } => format!("{} skipped {}", who(*player), bird(*card)),
        LogEvent::HuntRolled {
            player,
            card,
            food,
            dice,
            success,
        } => format!(
            "{} hunted for {} with {}: rolled {} -> {}",
            who(*player),
            food_name(*food),
            bird(*card),
            dice.iter().map(|&d| crate::die_name(d)).collect::<Vec<_>>().join(", "),
            if *success { "success" } else { "failed" }
        ),
        LogEvent::HuntRevealed {
            player,
            card,
            revealed,
            success,
        } => format!(
            "{} hunted with {}: revealed {} ({}cm) -> {}",
            who(*player),
            bird(*card),
            bird(*revealed),
            BIRDS[*revealed as usize].wingspan,
            if *success { "tucked it" } else { "discarded it" }
        ),
        LogEvent::RoundScored {
            round,
            goal,
            counts,
            points,
        } => {
            let mut out = format!("End of round {round} goal: {}", goal_text(*goal));
            for (seat, (count, points)) in counts.iter().zip(points).enumerate() {
                out += &format!(
                    "\n    {}: {count} -> {} point{}",
                    player_name(seat, me),
                    points,
                    if *points == 1 { "" } else { "s" }
                );
            }
            out
        }
    }
}

/// Print the events recorded by the game since the last call, as indented lines.
pub fn print_log(game: &mut Game, me: usize) {
    for e in game.take_log() {
        println!("  {}", describe(&e, me));
    }
}

/// Every player's final score, itemised.
pub fn final_scores(game: &Game, me: usize) -> String {
    let scores = game.scores();
    let mut out = String::new();
    for (seat, p) in game.players.iter().enumerate() {
        let b = &p.board;
        let goals: u32 = p.goal_points.iter().map(|&g| g as u32).sum();
        out += &format!("\n{}: {} points\n", player_name(seat, me), scores[seat]);
        out += &format!("    Birds:        {:>3}\n", b.bird_points());
        out += &format!("    Eggs:         {:>3}\n", b.eggs());
        out += &format!("    Cached food:  {:>3}\n", b.cached());
        out += &format!("    Tucked cards: {:>3}\n", b.tucked());
        let rounds: Vec<String> = p.goal_points.iter().map(|g| g.to_string()).collect();
        out += &format!("    Round goals:  {goals:>3}  ({})\n", rounds.join(" + "));
        for &card in &p.bonus {
            out += &format!(
                "    Bonus, {}: {}\n",
                BONUS_CARDS[card as usize].name,
                bonus_points(card as usize, b, p.hand.len())
            );
        }
        if p.bonus.is_empty() {
            out += "    Bonus cards:    0\n";
        }
    }
    out
}
