//! Plain-ASCII drawings of cards for the terminal.

use wingspan_core::cards::{BIRDS, BONUS_CARDS};
use wingspan_core::score::{Goal, bonus_points};
use wingspan_core::state::Player;
use wingspan_core::types::{BirdSlot, Color, CostItem, Food, FoodCost, Habitat, NestType};

pub const CARD_WIDTH: usize = 40;

pub fn food_upper(f: Food) -> &'static str {
    ["WORM", "SEED", "FRUIT", "FISH", "MOUSE"][f as usize]
}

pub fn habitat_upper(h: Habitat) -> &'static str {
    ["FOREST", "GRASSLAND", "WETLANDS"][h as usize]
}

pub fn nest_upper(n: NestType) -> &'static str {
    ["NONE", "PLATFORM", "BOWL", "CAVITY", "GROUND", "STAR"][n as usize]
}

fn fit(text: &str, width: usize) -> String {
    let chars: Vec<char> = text.chars().collect();
    let shown: String = if chars.len() > width {
        chars[..width.saturating_sub(3)].iter().collect::<String>() + "..."
    } else {
        text.to_string()
    };
    format!("{shown:<width$}")
}

fn left_right(left: &str, right: &str, width: usize) -> String {
    let room = width.saturating_sub(right.chars().count() + 1);
    format!("{} {}", fit(left, room), right)
}

/// Greedy word wrap; words longer than a line are broken.
pub fn wrap(text: &str, width: usize) -> Vec<String> {
    let mut lines = vec![];
    let mut line = String::new();
    for word in text.split_whitespace() {
        let mut word = word.to_string();
        while word.chars().count() > width {
            if !line.is_empty() {
                lines.push(std::mem::take(&mut line));
            }
            lines.push(word.chars().take(width).collect());
            word = word.chars().skip(width).collect();
        }
        if !line.is_empty() && line.chars().count() + 1 + word.chars().count() > width {
            lines.push(std::mem::take(&mut line));
        }
        if !line.is_empty() {
            line.push(' ');
        }
        line += &word;
    }
    if !line.is_empty() {
        lines.push(line);
    }
    lines
}

pub fn cost_text(card: u8) -> String {
    match BIRDS[card as usize].cost {
        FoodCost::Sum([]) => "free".into(),
        FoodCost::Sum(items) => items
            .iter()
            .map(|i| match i {
                CostItem::Wild => "WILD",
                CostItem::Of(f) => food_upper(*f),
            })
            .collect::<Vec<_>>()
            .join("+"),
        FoodCost::Union(foods) => foods.iter().map(|&f| food_upper(f)).collect::<Vec<_>>().join(" or "),
    }
}

/// Draw a bird card; pass the bird's state on a board to show its eggs, cached food and tucked cards too.
pub fn bird_card(card: u8, state: Option<&BirdSlot>) -> Vec<String> {
    let b = &BIRDS[card as usize];
    let inner = CARD_WIDTH - 4;
    let border = format!("+{}+", "-".repeat(CARD_WIDTH - 2));
    let row = |text: &str| format!("| {} |", fit(text, inner));
    let habitats = b
        .habitats
        .iter()
        .map(|&h| habitat_upper(h))
        .collect::<Vec<_>>()
        .join("/");
    let mut lines = vec![
        border.clone(),
        row(&left_right(b.name, &format!("{} pts", b.points), inner)),
        row(&left_right(&habitats, &format!("{}cm", b.wingspan), inner)),
        border.clone(),
        row(&format!("Cost: {}", cost_text(card))),
    ];
    lines.push(row(&match (b.nest, state) {
        (NestType::None, _) => "Nest: none".to_string(),
        (nest, None) => format!("Nest: {}, holds {}", nest_upper(nest), b.nest_size),
        (nest, Some(s)) => {
            let slots: String = (0..b.nest_size)
                .map(|i| if i < s.eggs { "[o]" } else { "[ ]" })
                .collect();
            format!("Nest: {} {slots}", nest_upper(nest))
        }
    }));
    lines.push(border.clone());
    let color = match b.power.color() {
        Color::Brown => "BROWN",
        Color::Pink => "PINK",
        Color::White => "WHITE",
    };
    let hunt = if b.power.is_hunt() {
        ", HUNT"
    } else if b.flock {
        ", FLOCK"
    } else {
        ""
    };
    if b.text.is_empty() {
        lines.push(row("No power"));
    } else {
        let (trigger, effect) = b.text.split_once(": ").unwrap_or(("", b.text));
        let heading = if trigger.is_empty() {
            format!("[{color}{hunt}]")
        } else {
            format!("{trigger} [{color}{hunt}]")
        };
        lines.push(row(&heading));
        for line in wrap(effect, inner) {
            lines.push(row(&line));
        }
    }
    if let Some(s) = state {
        let mut notes = vec![];
        if s.cached > 0 {
            notes.push(format!("{} cached", s.cached));
        }
        if s.tucked > 0 {
            notes.push(format!("{} tucked", s.tucked));
        }
        if matches!(b.power.color(), Color::Pink) {
            notes.push(if s.pink_ready { "power ready" } else { "power used" }.to_string());
        }
        lines.push(border.clone());
        let text = if notes.is_empty() {
            "(nothing on this bird)".to_string()
        } else {
            notes.join(", ")
        };
        for line in wrap(&text, inner) {
            lines.push(row(&line));
        }
    }
    lines.push(border);
    lines
}

/// Lay blocks of lines side by side, wrapping onto new rows when `max_width` would be exceeded.
pub fn side_by_side(blocks: &[Vec<String>], gap: usize, max_width: usize) -> String {
    let mut rows: Vec<Vec<&Vec<String>>> = vec![];
    let mut used = 0;
    for block in blocks {
        let w = block.iter().map(|l| l.chars().count()).max().unwrap_or(0);
        if rows.is_empty() || used + gap + w > max_width {
            rows.push(vec![]);
            used = 0;
        }
        used += w + if rows.last().unwrap().is_empty() { 0 } else { gap };
        rows.last_mut().unwrap().push(block);
    }
    let mut out = vec![];
    for row in rows {
        let height = row.iter().map(|b| b.len()).max().unwrap_or(0);
        for i in 0..height {
            let cells: Vec<String> = row
                .iter()
                .map(|b| {
                    let w = b.iter().map(|l| l.chars().count()).max().unwrap_or(0);
                    format!("{:<w$}", b.get(i).map_or("", |s| s.as_str()))
                })
                .collect();
            out.push(cells.join(&" ".repeat(gap)).trim_end().to_string());
        }
    }
    out.join("\n")
}

pub fn bird_cards(cards: &[u8], width: usize) -> String {
    if cards.is_empty() {
        return "(none)".into();
    }
    side_by_side(&cards.iter().map(|&c| bird_card(c, None)).collect::<Vec<_>>(), 2, width)
}

/// A bonus card's name and rule, with what it is worth to `owner` right now when given.
pub fn bonus_card(card: u8, owner: Option<&Player>) -> String {
    let c = &BONUS_CARDS[card as usize];
    match owner {
        Some(p) => format!(
            "\n{} (currently worth {} points)\n{}",
            c.name,
            bonus_points(card as usize, &p.board, p.hand.len()),
            c.text
        ),
        None => format!("\n{}\n{}", c.name, c.text),
    }
}

pub fn goal_text(goal: Goal) -> String {
    match goal {
        Goal::EggsInNestType(n) => format!("Number of eggs in {} nests", nest_upper(n)),
        Goal::NestsOfTypeWithEgg(n) => format!("Number of {} nests with an egg", nest_upper(n)),
        Goal::BirdsInHabitat(h) => format!("Number of birds in {}", habitat_upper(h)),
        Goal::EggsInHabitat(h) => format!("Number of eggs in {}", habitat_upper(h)),
        Goal::TotalBirds => "Total number of birds".into(),
        Goal::SetsOfEggsInEachHabitat => "Sets of eggs in each habitat".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn predator_and_flocking_powers_are_labelled_on_the_card() {
        let text = |label: &str| {
            let card = (0..BIRDS.len() as u8)
                .find(|&c| match label {
                    "HUNT" => BIRDS[c as usize].power.is_hunt(),
                    _ => BIRDS[c as usize].flock,
                })
                .unwrap();
            bird_card(card, None).join("\n")
        };
        assert!(text("HUNT").contains(", HUNT]"));
        assert!(text("FLOCK").contains(", FLOCK]"));
    }
}
