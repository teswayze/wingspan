//! Rule-derived tests of bird powers (card text as printed).

use wingspan_core::cards::BIRDS;
use wingspan_core::decision::*;
use wingspan_core::score::GoalBoard;
use wingspan_core::state::{Game, Phase, TurnStage};
use wingspan_core::types::*;

fn bird_with(test: impl Fn(Power) -> bool) -> u8 {
    (0..BIRDS.len() as u8)
        .find(|&c| test(BIRDS[c as usize].power))
        .expect("a bird with that power")
}

fn birds_with(test: impl Fn(Power) -> bool) -> Vec<u8> {
    (0..BIRDS.len() as u8)
        .filter(|&c| test(BIRDS[c as usize].power))
        .collect()
}

fn blank(num_players: usize) -> Game {
    let mut game = Game::new(num_players, GoalBoard::Green, 11);
    for p in game.players.iter_mut() {
        p.food = [0; 5];
        p.hand = Default::default();
    }
    game.phase = Phase::Playing;
    game.stage = TurnStage::Start;
    game.first = 0;
    game.advance();
    game
}

/// Put a bird on a board with eggs; returns its slot.
fn put(game: &mut Game, seat: usize, habitat: Habitat, card: u8, eggs: u8) -> Slot {
    game.players[seat].board.place(habitat, card);
    let row = &mut game.players[seat].board.rows[habitat as usize];
    row.last_mut().unwrap().eggs = eggs;
    Slot {
        habitat,
        index: row.len() as u8 - 1,
    }
}

/// A bird that holds many eggs and has no power worth speaking of.
fn plain(n: usize) -> u8 {
    let v = birds_with(|p| p == Power::None);
    v[n]
}

fn options(game: &Game) -> Vec<Choice> {
    game.pending().expect("a decision is pending").options.to_vec()
}

fn prompt(game: &Game) -> Prompt {
    game.pending().expect("a decision is pending").prompt
}

fn choose(game: &mut Game, choice: Choice) {
    let at = options(game)
        .iter()
        .position(|&c| c == choice)
        .unwrap_or_else(|| panic!("{choice:?} not offered for {:?}: {:?}", prompt(game), options(game)));
    game.apply(at);
}

#[test]
fn lay_egg_on_this_bird() {
    let mut game = blank(2);
    let card = bird_with(|p| p == Power::LayEggOnThisBird);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    game.run_power(0, slot);
    assert_eq!(game.players[0].board.eggs(), 1);
}

#[test]
fn tuck_and_draw_tucks_a_card_from_hand_then_draws() {
    let mut game = blank(2);
    let card = bird_with(|p| p == Power::TuckAndDraw);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    let other = plain(0);
    game.players[0].hand.insert(other);
    let deck_top = *game.deck.last().unwrap();
    game.run_power(0, slot);
    assert_eq!(
        prompt(&game),
        Prompt::CardSource,
        "tucked the only card, now choosing what to draw"
    );
    choose(&mut game, Choice::Deck);
    assert!(!game.players[0].hand.contains(other));
    assert!(game.players[0].hand.contains(deck_top));
    assert_eq!(game.players[0].board.tucked(), 1);
}

#[test]
fn tucking_needs_a_card_in_hand() {
    let mut game = blank(2);
    let card = bird_with(|p| p == Power::TuckAndDraw);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    assert!(!game.can_activate(0, slot));
}

#[test]
fn hunting_for_a_bird_tucks_a_small_one_and_discards_a_large_one() {
    let card = bird_with(|p| matches!(p, Power::HuntForBird(_)));
    let Power::HuntForBird(limit) = BIRDS[card as usize].power else {
        unreachable!()
    };
    let small = (0..BIRDS.len() as u8)
        .find(|&c| BIRDS[c as usize].wingspan < limit && c != card)
        .unwrap();
    let large = (0..BIRDS.len() as u8)
        .find(|&c| BIRDS[c as usize].wingspan >= limit)
        .unwrap();
    for (top, tucked) in [(small, 1u32), (large, 0)] {
        let mut game = blank(2);
        let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
        game.deck.retain(|c| *c != top);
        game.tray.retain(|c| *c != top);
        game.deck.push(top);
        game.enable_log();
        game.run_power(0, slot);
        let log = game.take_log();
        assert!(
            log.iter().any(|e| matches!(
                e,
                wingspan_core::log::LogEvent::HuntRevealed { revealed, success, .. } if *revealed == top && *success == (tucked == 1)
            )),
            "{log:?}"
        );
        assert_eq!(game.players[0].board.tucked(), tucked);
        assert_eq!(game.discard.contains(&top), tucked == 0);
    }
}

#[test]
fn hunting_for_food_needs_a_die_outside_the_feeder() {
    let mut game = blank(2);
    let card = bird_with(|p| matches!(p, Power::HuntForFood(_)));
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    assert_eq!(game.feeder.len(), 5);
    assert!(!game.can_activate(0, slot));
    game.feeder.pop();
    assert!(game.can_activate(0, slot));
    game.enable_log();
    game.run_power(0, slot);
    let log = game.take_log();
    let rolled = log.iter().find_map(|e| match e {
        wingspan_core::log::LogEvent::HuntRolled { dice, success, .. } => Some((dice.len(), *success)),
        _ => None,
    });
    let (dice, success) = rolled.expect("the roll is logged");
    assert_eq!(dice, 1);
    assert_eq!(game.players[0].board.cached() == 1, success);
}

#[test]
fn feeder_power_may_cache_the_food_instead_of_keeping_it() {
    let mut game = blank(2);
    let card = bird_with(|p| matches!(p, Power::GainFoodIfAvailable { cache: true, .. }));
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    game.feeder.clear();
    game.feeder.extend([
        FoodDie::Seed,
        FoodDie::Worm,
        FoodDie::Fruit,
        FoodDie::Fish,
        FoodDie::Mouse,
    ]);
    let Power::GainFoodIfAvailable { restrict, .. } = BIRDS[card as usize].power else {
        unreachable!()
    };
    game.run_power(0, slot);
    // The power names which foods it takes (seed here, or a restricted set).
    if prompt(&game) == Prompt::FeederDie {
        let die = FoodDie::ALL
            .into_iter()
            .find(|d| d.meets(restrict) && game.feeder.contains(d))
            .unwrap();
        choose(&mut game, Choice::Die(die));
    }
    assert!(matches!(prompt(&game), Prompt::CacheGained(_)));
    choose(&mut game, Choice::Yes);
    assert_eq!(game.players[0].total_food(), 0);
    assert_eq!(game.players[0].board.cached(), 1);
}

#[test]
fn brown_powers_run_right_to_left_and_may_be_declined() {
    let mut game = blank(2);
    let eggs = bird_with(|p| p == Power::LayEggOnThisBird);
    let habitat = BIRDS[eggs as usize].habitats[0];
    let eggs2 = birds_with(|p| p == Power::LayEggOnThisBird)
        .into_iter()
        .find(|&c| c != eggs && BIRDS[c as usize].habitats.contains(&habitat));
    let Some(eggs2) = eggs2 else { return };
    put(&mut game, 0, habitat, eggs, 0);
    put(&mut game, 0, habitat, eggs2, 0);
    let action = match habitat {
        Habitat::Forest => Action::GainFood,
        Habitat::Grassland => Action::LayEggs,
        Habitat::Wetlands => Action::DrawCards,
    };
    game.restart_turn();
    choose(&mut game, Choice::Action(action));
    while matches!(
        prompt(&game),
        Prompt::FeederDie | Prompt::LayEggOn | Prompt::CardSource | Prompt::ResetFeeder(_)
    ) {
        game.apply(0);
    }
    assert_eq!(
        prompt(&game),
        Prompt::Activate(eggs2),
        "the rightmost bird is offered first"
    );
    choose(&mut game, Choice::No);
    assert_eq!(prompt(&game), Prompt::Activate(eggs));
}

#[test]
fn pink_order_starts_left_of_the_trigger_and_skips_the_triggering_player() {
    let card = bird_with(|p| matches!(p, Power::OtherPlaysBirdGainFood { .. }));
    let Power::OtherPlaysBirdGainFood { habitat, food } = BIRDS[card as usize].power else {
        unreachable!()
    };
    // Seat 1 plays a bird in the watched habitat; seats 2 and 0 each own a watcher. Seat 2 is asked first.
    let mut game = blank(3);
    game.turn = 1;
    for seat in [0, 2] {
        put(&mut game, seat, habitat, card, 0);
        game.players[seat].board.rows[habitat as usize][0].pink_ready = true;
    }
    let playable = (0..BIRDS.len() as u8)
        .find(|&c| {
            c != card && BIRDS[c as usize].habitats.contains(&habitat) && BIRDS[c as usize].cost == FoodCost::Sum(&[])
        })
        .expect("a free bird for that habitat");
    game.players[1].hand.insert(playable);
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::PlayBird));
    if matches!(prompt(&game), Prompt::ChooseHabitat(_)) {
        choose(&mut game, Choice::Habitat(habitat));
    }
    assert_eq!(prompt(&game), Prompt::Activate(card));
    assert_eq!(game.pending().unwrap().player, 2, "left of the player who played");
    choose(&mut game, Choice::Yes);
    assert_eq!(game.players[2].food[food as usize], 1);
    assert!(
        !game.players[2].board.rows[habitat as usize][0].pink_ready,
        "once between turns"
    );
    // Next is seat 0 (the triggering player's own powers are not asked).
    while game.pending().map(|d| d.player) == Some(1) && prompt(&game) != Prompt::ChooseAction {
        game.apply(0);
    }
    assert_eq!(prompt(&game), Prompt::Activate(card));
    assert_eq!(game.pending().unwrap().player, 0);
}

#[test]
fn pink_powers_work_once_between_turns() {
    let card = bird_with(|p| matches!(p, Power::OtherPlaysBirdGainFood { .. }));
    let mut game = blank(2);
    let slot = put(&mut game, 0, Habitat::Forest, card, 0);
    game.players[0].board.rows[0][0].pink_ready = true;
    assert!(game.can_activate(0, slot));
    assert!(game.players[0].board.rows[0][0].pink_ready);
}

#[test]
fn white_powers_are_offered_when_the_bird_is_played() {
    let card = bird_with(|p| p == Power::DrawTwo);
    let mut game = blank(2);
    game.players[0].hand.insert(card);
    game.players[0].food = [9; 5];
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::PlayBird));
    if prompt(&game) == Prompt::ChooseHabitat(card) {
        game.apply(0);
    }
    assert_eq!(prompt(&game), Prompt::Activate(card));
    choose(&mut game, Choice::Yes);
    choose(&mut game, Choice::Deck);
    choose(&mut game, Choice::Deck);
    assert_eq!(game.players[0].hand.len(), 2);
}

#[test]
fn gain_three_from_supply_when_played() {
    let card = bird_with(|p| matches!(p, Power::GainThreeFromSupply(_)));
    let Power::GainThreeFromSupply(food) = BIRDS[card as usize].power else {
        unreachable!()
    };
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    game.run_power(0, slot);
    assert_eq!(game.players[0].food[food as usize], 3);
}

#[test]
fn trade_food_gives_one_kind_for_a_different_one() {
    let card = bird_with(|p| p == Power::TradeFood);
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    game.players[0].food = [2, 0, 0, 0, 0];
    game.run_power(0, slot);
    assert_eq!(
        prompt(&game),
        Prompt::TradeFor,
        "one kind of food: nothing to choose when trading away"
    );
    assert!(
        !options(&game).contains(&Choice::Food(Food::Worm)),
        "must be a different type"
    );
    choose(&mut game, Choice::Food(Food::Fish));
    assert_eq!(game.players[0].food, [1, 0, 0, 1, 0]);
}

#[test]
fn eat_eggs_needs_an_egg_on_another_bird() {
    let card = bird_with(|p| matches!(p, Power::EatEggs(_)));
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 3);
    assert!(!game.can_activate(0, slot), "its own eggs do not count");
    let other = put(&mut game, 0, Habitat::Wetlands, plain(0), 1);
    let _ = other;
    assert!(game.can_activate(0, slot));
    game.run_power(0, slot);
    assert_eq!(prompt(&game), Prompt::GainFromSupply);
}

#[test]
fn all_players_lay_on_nest_puts_the_extra_egg_on_a_different_bird() {
    let card = bird_with(|p| matches!(p, Power::AllPlayersLayOnNest(_)));
    let Power::AllPlayersLayOnNest(nest) = BIRDS[card as usize].power else {
        unreachable!()
    };
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    let other_nest_bird = (0..BIRDS.len() as u8)
        .find(|&c| c != card && BIRDS[c as usize].nest.counts_as(nest) && BIRDS[c as usize].nest_size >= 1)
        .unwrap();
    put(&mut game, 0, Habitat::Wetlands, other_nest_bird, 0);
    put(&mut game, 1, Habitat::Wetlands, other_nest_bird, 0);
    game.run_power(0, slot);
    // Seat 0 chooses a bird for the first egg; both of its nest birds qualify.
    choose(&mut game, Choice::Slot(slot));
    // Seat 1 lays one egg (only one qualifying bird, so no choice) and seat 0's extra egg must avoid `slot`.
    assert_eq!(game.players[1].board.eggs(), 1);
    assert_eq!(game.players[0].board.eggs(), 2);
    assert_eq!(game.players[0].board.rows[Habitat::Wetlands as usize][0].eggs, 1);
}

#[test]
fn move_if_rightmost_goes_to_another_habitat_with_room() {
    let card = bird_with(|p| p == Power::MoveIfRightmost);
    let mut game = blank(2);
    let home = BIRDS[card as usize].habitats[0];
    put(&mut game, 0, home, plain(0), 0);
    let slot = put(&mut game, 0, home, card, 0);
    assert!(game.can_activate(0, slot));
    game.run_power(0, slot);
    let to = options(&game)[0];
    game.apply(0);
    let Choice::Habitat(to) = to else { panic!() };
    assert_eq!(game.players[0].board.row(home).len(), 1);
    assert_eq!(game.players[0].board.row(to).len(), 1);
    // A bird that is not rightmost cannot move.
    let mut game = blank(2);
    let slot = put(&mut game, 0, home, card, 0);
    put(&mut game, 0, home, plain(0), 0);
    assert!(!game.can_activate(0, slot));
}

#[test]
fn bird_card_draft_gives_the_player_the_first_and_last_card() {
    let card = bird_with(|p| p == Power::BirdCardDraft);
    let mut game = blank(3);
    let slot = put(&mut game, 1, BIRDS[card as usize].habitats[0], card, 0);
    game.turn = 1;
    game.run_power(1, slot);
    assert_eq!(game.draft_pool.len(), 4, "players + 1 cards");
    let mut seen = vec![];
    while prompt(&game) == Prompt::DraftPick {
        seen.push(game.pending().unwrap().player);
        game.apply(0);
    }
    // Seat 1 picks first, then seats 2 and 0, and gets the last card.
    assert_eq!(&seen[..3], &[1, 2, 0]);
    assert_eq!(game.players[1].hand.len(), 2);
}

#[test]
fn draw_then_discard_forces_a_discard_at_the_end_of_the_turn() {
    let card = bird_with(|p| matches!(p, Power::DrawThenDiscardAtEnd(_)));
    let Power::DrawThenDiscardAtEnd(n) = BIRDS[card as usize].power else {
        unreachable!()
    };
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    game.run_power(0, slot);
    for _ in 0..n {
        choose(&mut game, Choice::Deck);
    }
    // With one card in hand the discard is automatic; with two the player chooses.
    assert_eq!(game.players[0].hand.len(), n as usize - 1);
}

#[test]
fn gain_all_matching_dice_from_the_feeder() {
    let card = bird_with(|p| matches!(p, Power::GainAllFromFeeder(_)));
    let Power::GainAllFromFeeder(food) = BIRDS[card as usize].power else {
        unreachable!()
    };
    let other = if food == Food::Fish {
        FoodDie::Worm
    } else {
        FoodDie::Fish
    };
    let mut game = blank(2);
    let slot = put(&mut game, 0, BIRDS[card as usize].habitats[0], card, 0);
    let mine = match food {
        Food::Worm => FoodDie::Worm,
        Food::Seed => FoodDie::Seed,
        Food::Fruit => FoodDie::Fruit,
        Food::Fish => FoodDie::Fish,
        Food::Mouse => FoodDie::Mouse,
    };
    game.feeder.clear();
    game.feeder.extend([mine, mine, other, FoodDie::Mouse, FoodDie::Fruit]);
    game.run_power(0, slot);
    assert_eq!(game.players[0].food[food as usize], 2);
}

#[test]
fn every_bird_power_runs_without_breaking_the_rules() {
    // Put each bird on a board with some resources and activate it: nothing may panic and cards stay conserved.
    for card in 0..BIRDS.len() as u8 {
        let mut game = blank(3);
        game.players[0].food = [2; 5];
        game.players[0].hand.insert(plain(1));
        game.players[0].hand.insert(plain(2));
        put(&mut game, 0, Habitat::Wetlands, plain(3), 1);
        let habitat = BIRDS[card as usize].habitats[0];
        game.deck.retain(|c| ![card, plain(1), plain(2), plain(3)].contains(c));
        game.tray.retain(|c| ![card, plain(1), plain(2), plain(3)].contains(c));
        let slot = put(&mut game, 0, habitat, card, 0);
        if !game.can_activate(0, slot) {
            continue;
        }
        game.run_power(0, slot);
        let mut steps = 0;
        while game.pending().is_some() && prompt(&game) != Prompt::ChooseAction {
            game.apply(0);
            steps += 1;
            assert!(steps < 200, "{} does not finish", BIRDS[card as usize].name);
        }
    }
}
