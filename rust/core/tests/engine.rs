//! Rule-derived tests of the turn structure and the four actions (bird powers are not implemented yet).

use wingspan_core::cards::BIRDS;
use wingspan_core::decision::*;
use wingspan_core::score::GoalBoard;
use wingspan_core::state::{Game, Phase, TurnStage};
use wingspan_core::types::*;

fn find(test: impl Fn(&BirdCard) -> bool) -> Vec<u8> {
    (0..BIRDS.len() as u8).filter(|&c| test(&BIRDS[c as usize])).collect()
}

/// A bird costing no food that lives only in this habitat and has no real power to speak of.
fn free_bird(habitat: Habitat, n: usize) -> u8 {
    find(|b| b.habitats == &[habitat][..] && b.cost == FoodCost::Sum(&[]))[n]
}

/// Birds that can hold at least two eggs, for filling a board by hand (any habitat; the engine is not asked to
/// validate hand-built positions). Taken from the end of the list so they never clash with `free_bird`.
fn filler(_habitat: Habitat, n: usize) -> u8 {
    *find(|b| b.nest_size >= 2).iter().rev().nth(n).unwrap()
}

/// Any bird that lives only in this habitat.
fn any_bird(habitat: Habitat) -> u8 {
    find(|b| b.habitats == &[habitat][..])[0]
}

/// A game in the middle of round 1 with empty hands and nothing on the boards, seat 0 to move.
fn blank(num_players: usize) -> Game {
    let mut game = Game::new(num_players, GoalBoard::Green, 7);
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
        .unwrap_or_else(|| panic!("{choice:?} is not offered for {:?}: {:?}", prompt(game), options(game)));
    game.apply(at);
}

fn place(game: &mut Game, seat: usize, habitat: Habitat, card: u8, eggs: u8) {
    game.players[seat].board.place(habitat, card);
    game.players[seat].board.rows[habitat as usize].last_mut().unwrap().eggs = eggs;
}

#[test]
fn deal_follows_the_setup_rules() {
    let game = Game::start(3, GoalBoard::Blue, 1);
    for p in &game.players {
        assert_eq!(p.hand.len(), 5);
        assert_eq!(p.food, [1; 5]);
        assert_eq!(p.bonus.len(), 2);
    }
    assert_eq!(game.tray.len(), 3);
    assert_eq!(game.feeder.len(), 5);
    assert_eq!(game.round, 1);
    // Seat 0 must discard: 5 food + 5 birds + 2 bonus cards on offer.
    assert_eq!(prompt(&game), Prompt::SetupDiscard);
    assert_eq!(options(&game).len(), 12);
}

#[test]
fn setup_ends_with_five_food_and_birds_and_one_bonus_card() {
    let mut game = Game::start(2, GoalBoard::Blue, 3);
    while game.phase != Phase::Playing || prompt(&game) == Prompt::SetupDiscard {
        game.apply(0);
    }
    for p in &game.players {
        assert_eq!(p.total_food() as usize + p.hand.len(), 5);
        assert_eq!(p.bonus.len(), 1);
        assert_eq!(p.actions_left, 8);
    }
    assert_eq!(game.bonus_discard.len(), 2);
    assert_eq!(prompt(&game), Prompt::ChooseAction);
}

#[test]
fn first_turn_with_nothing_offers_only_gain_food_and_draw() {
    let game = blank(2);
    assert_eq!(
        options(&game),
        vec![Choice::Action(Action::GainFood), Choice::Action(Action::DrawCards)]
    );
}

#[test]
fn lay_eggs_needs_a_bird_and_play_bird_needs_a_playable_one() {
    let mut game = blank(2);
    let bird = free_bird(Habitat::Forest, 0);
    game.players[0].hand.insert(bird);
    game.restart_turn();
    assert!(options(&game).contains(&Choice::Action(Action::PlayBird)));
    assert!(!options(&game).contains(&Choice::Action(Action::LayEggs)));
}

#[test]
fn gain_food_takes_one_die_with_an_empty_forest() {
    let mut game = blank(2);
    game.feeder.clear();
    game.feeder.extend([
        FoodDie::Worm,
        FoodDie::Seed,
        FoodDie::Fish,
        FoodDie::Fish,
        FoodDie::Mouse,
    ]);
    choose(&mut game, Choice::Action(Action::GainFood));
    assert_eq!(prompt(&game), Prompt::FeederDie);
    assert_eq!(
        options(&game),
        vec![
            Choice::Die(FoodDie::Worm),
            Choice::Die(FoodDie::Seed),
            Choice::Die(FoodDie::Fish),
            Choice::Die(FoodDie::Mouse)
        ]
    );
    choose(&mut game, Choice::Die(FoodDie::Fish));
    assert_eq!(game.players[0].food, [0, 0, 0, 1, 0]);
    assert_eq!(game.feeder.len(), 4);
    // Turn passed to seat 1.
    assert_eq!(game.current(), 1);
    assert_eq!(game.players[0].actions_left, 7);
}

#[test]
fn gain_food_amounts_follow_the_forest_row() {
    // 0 birds: 1; 2 birds: 2; 4 birds: 3 (odd counts also offer a bird for an extra food).
    for (birds, expected) in [(0usize, 1u8), (2, 2), (4, 3)] {
        let mut game = blank(2);
        for i in 0..birds {
            place(&mut game, 0, Habitat::Forest, filler(Habitat::Forest, i), 0);
        }
        game.feeder.clear();
        game.feeder.extend([
            FoodDie::Worm,
            FoodDie::Seed,
            FoodDie::Fruit,
            FoodDie::Fish,
            FoodDie::Mouse,
        ]);
        game.restart_turn();
        choose(&mut game, Choice::Action(Action::GainFood));
        for _ in 0..expected {
            game.apply(0);
        }
        assert_eq!(
            game.players[0].total_food(),
            expected as u32,
            "{birds} birds in the forest"
        );
    }
}

#[test]
fn odd_forest_row_may_discard_a_bird_for_one_more_food() {
    let mut game = blank(2);
    place(&mut game, 0, Habitat::Forest, filler(Habitat::Forest, 0), 0);
    let spare = any_bird(Habitat::Wetlands);
    game.players[0].hand.insert(spare);
    game.feeder.clear();
    game.feeder.extend([
        FoodDie::Worm,
        FoodDie::Seed,
        FoodDie::Fruit,
        FoodDie::Fish,
        FoodDie::Mouse,
    ]);
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::GainFood));
    choose(&mut game, Choice::Die(FoodDie::Worm));
    assert_eq!(prompt(&game), Prompt::DiscardBirdForFood);
    choose(&mut game, Choice::Yes);
    // The only bird in hand is discarded without asking; then a second die is taken.
    assert_eq!(prompt(&game), Prompt::FeederDie);
    game.apply(0);
    assert_eq!(game.players[0].total_food(), 2);
    assert!(game.players[0].hand.is_empty());
    assert_eq!(game.discard.as_slice(), &[spare]);
}

#[test]
fn all_dice_the_same_may_be_rerolled_before_taking_food() {
    let mut game = blank(2);
    game.feeder.clear();
    game.feeder.extend([FoodDie::Seed; 5]);
    choose(&mut game, Choice::Action(Action::GainFood));
    assert_eq!(prompt(&game), Prompt::ResetFeeder(FoodDie::Seed));
    choose(&mut game, Choice::No);
    // Every die shows seed, so there is nothing to choose between: the food is taken and the turn passes.
    assert_eq!(game.players[0].food, [0, 1, 0, 0, 0]);
    assert_eq!(game.feeder.len(), 4);
    assert_eq!(game.current(), 1);
}

#[test]
fn rerolling_the_feeder_gives_five_new_dice() {
    let mut game = blank(2);
    game.feeder.clear();
    game.feeder.extend([FoodDie::Seed; 5]);
    choose(&mut game, Choice::Action(Action::GainFood));
    choose(&mut game, Choice::Yes);
    assert_eq!(game.feeder.len(), 5);
    assert!(matches!(prompt(&game), Prompt::FeederDie | Prompt::ResetFeeder(_)));
}

#[test]
fn worm_or_seed_die_asks_which_food() {
    let mut game = blank(2);
    game.feeder.clear();
    game.feeder.extend([
        FoodDie::WormOrSeed,
        FoodDie::Fish,
        FoodDie::Fish,
        FoodDie::Mouse,
        FoodDie::Fruit,
    ]);
    choose(&mut game, Choice::Action(Action::GainFood));
    choose(&mut game, Choice::Die(FoodDie::WormOrSeed));
    assert_eq!(prompt(&game), Prompt::DieFace(FoodDie::WormOrSeed));
    assert_eq!(options(&game), vec![Choice::Food(Food::Worm), Choice::Food(Food::Seed)]);
    choose(&mut game, Choice::Food(Food::Seed));
    assert_eq!(game.players[0].food, [0, 1, 0, 0, 0]);
}

#[test]
fn emptied_feeder_is_rerolled() {
    let mut game = blank(2);
    game.feeder.clear();
    game.feeder.push(FoodDie::Fish);
    choose(&mut game, Choice::Action(Action::GainFood));
    choose(&mut game, Choice::No); // all dice agree (one die), declining the reroll
    assert_eq!(game.players[0].food, [0, 0, 0, 1, 0]);
    assert_eq!(game.feeder.len(), 5, "an empty feeder is rerolled");
}

#[test]
fn lay_eggs_follows_the_grassland_row() {
    let mut game = blank(2);
    for i in 0..3 {
        place(&mut game, 0, Habitat::Forest, filler(Habitat::Forest, i), 0);
    }
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::LayEggs));
    // No grassland birds: 2 eggs, each placed on a bird with room (every bird here has a nest of at least 1).
    choose_first(&mut game);
    choose_first(&mut game);
    assert_eq!(game.players[0].board.eggs(), 2);
}

fn choose_first(game: &mut Game) {
    game.apply(0);
}

#[test]
fn lay_eggs_fills_nests_up_to_their_size_only() {
    let mut game = blank(2);
    let small = find(|b| b.nest_size == 1 && b.habitats.len() == 1)[0];
    let habitat = BIRDS[small as usize].habitats[0];
    place(&mut game, 0, habitat, small, 1);
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::LayEggs));
    // The only bird is full, so no egg can be laid and the turn simply passes.
    assert_eq!(game.players[0].board.eggs(), 1);
    assert_eq!(game.current(), 1);
}

#[test]
fn draw_cards_from_tray_or_deck_and_the_tray_refills_after_the_turn() {
    let mut game = blank(2);
    let tray = game.tray.clone();
    let deck_top = *game.deck.last().unwrap();
    choose(&mut game, Choice::Action(Action::DrawCards));
    assert_eq!(prompt(&game), Prompt::CardSource);
    let mut sorted = tray.to_vec();
    sorted.sort();
    let mut expected: Vec<Choice> = sorted.iter().map(|&c| Choice::Bird(c)).collect();
    expected.push(Choice::Deck);
    assert_eq!(options(&game), expected);
    choose(&mut game, Choice::Deck);
    assert!(game.players[0].hand.contains(deck_top));
    assert_eq!(game.tray.len(), 3, "tray is refilled at the end of the turn");
    assert!(game.tray.iter().all(|c| tray.contains(c) || *c != deck_top));
}

#[test]
fn playing_a_bird_costs_food_and_eggs_by_column() {
    let mut game = blank(2);
    game.players[0].hand.insert(free_bird(Habitat::Forest, 0));
    game.restart_turn();
    // First column is free: no eggs and no food needed.
    choose(&mut game, Choice::Action(Action::PlayBird));
    assert_eq!(game.players[0].board.row(Habitat::Forest).len(), 1);
    assert!(game.players[0].hand.is_empty());

    // Columns 2 and 3 cost one egg, columns 4 and 5 two eggs.
    for (column, eggs_needed) in [(1usize, 1u8), (2, 1), (3, 2), (4, 2)] {
        for eggs in [eggs_needed - 1, eggs_needed] {
            let mut game = blank(2);
            for i in 0..column {
                place(&mut game, 0, Habitat::Forest, filler(Habitat::Forest, i), 0);
            }
            game.players[0].board.rows[0][0].eggs = eggs;
            game.players[0].hand.insert(free_bird(Habitat::Forest, 0));
            game.restart_turn();
            let can_play = options(&game).contains(&Choice::Action(Action::PlayBird));
            assert_eq!(can_play, eggs >= eggs_needed, "column {} with {eggs} eggs", column + 1);
            if can_play {
                choose(&mut game, Choice::Action(Action::PlayBird));
                assert_eq!(game.players[0].board.row(Habitat::Forest).len(), column + 1);
                assert_eq!(
                    game.players[0].board.eggs(),
                    0,
                    "column {} costs {eggs_needed} eggs",
                    column + 1
                );
            }
        }
    }
}

#[test]
fn playing_a_bird_pays_food_with_a_choice_of_what_to_spend() {
    // A union cost ("worm or fish") lets you choose which; two non-matching foods can stand in for one.
    let birds = find(|b| b.cost == FoodCost::Union(&[Food::Worm, Food::Fish]) && b.habitats.len() == 1);
    let bird = birds[0];
    let habitat = BIRDS[bird as usize].habitats[0];
    let mut game = blank(2);
    game.players[0].hand.insert(bird);
    game.players[0].food = [1, 0, 0, 1, 1];
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::PlayBird));
    assert_eq!(prompt(&game), Prompt::PayFood { left: 1 });
    assert_eq!(options(&game), vec![Choice::Food(Food::Worm), Choice::Food(Food::Fish)]);
    choose(&mut game, Choice::Food(Food::Fish));
    assert_eq!(game.players[0].food, [1, 0, 0, 0, 1]);
    assert_eq!(game.players[0].board.row(habitat).len(), 1);
}

#[test]
fn multi_habitat_birds_ask_where_to_go() {
    let bird = find(|b| b.habitats.len() == 3 && b.cost == FoodCost::Sum(&[]))[0];
    let mut game = blank(2);
    game.players[0].hand.insert(bird);
    game.restart_turn();
    choose(&mut game, Choice::Action(Action::PlayBird));
    assert_eq!(prompt(&game), Prompt::ChooseHabitat(bird));
    assert_eq!(options(&game).len(), 3);
    choose(&mut game, Choice::Habitat(Habitat::Wetlands));
    assert_eq!(game.players[0].board.row(Habitat::Wetlands).len(), 1);
}

#[test]
fn rounds_give_eight_seven_six_five_actions_and_the_first_player_rotates() {
    let mut game = blank(3);
    let mut firsts = vec![];
    for round in 1..=4u8 {
        assert_eq!(game.round, round);
        firsts.push(game.first);
        for p in &game.players {
            assert_eq!(p.actions_left, 9 - round);
        }
        let mut turns = 0;
        while game.round == round && !game.is_over() {
            // Always draw cards: the simplest action that is always available.
            choose(&mut game, Choice::Action(Action::DrawCards));
            while game.pending().is_some() && prompt(&game) != Prompt::ChooseAction {
                game.apply(0);
            }
            turns += 1;
        }
        assert_eq!(turns, 3 * (9 - round as usize));
    }
    assert_eq!(firsts.len(), 4);
    assert_eq!(firsts[1], (firsts[0] + 1) % 3);
    assert_eq!(firsts[2], (firsts[0] + 2) % 3);
    assert_eq!(firsts[3], firsts[0]);
    assert!(game.is_over());
    for p in &game.players {
        assert_eq!(p.goal_points.len(), 4);
    }
}

#[test]
fn tray_is_discarded_and_refilled_between_rounds() {
    let mut game = blank(2);
    let before = game.tray.clone();
    while game.round == 1 {
        choose(&mut game, Choice::Action(Action::GainFood));
        while game.pending().is_some() && prompt(&game) != Prompt::ChooseAction {
            game.apply(0);
        }
    }
    assert_eq!(game.tray.len(), 3);
    assert!(game.tray.iter().all(|c| !before.contains(c)));
    for c in before {
        assert!(game.discard.contains(&c));
    }
}

#[test]
fn random_games_finish_and_conserve_cards() {
    for seed in 0..3000u64 {
        let n = 2 + (seed % 4) as usize;
        let mut game = Game::start(
            n,
            if seed % 2 == 0 {
                GoalBoard::Blue
            } else {
                GoalBoard::Green
            },
            seed,
        );
        let mut steps = 0;
        let mut rng = wingspan_core::rng::Rng::new(seed ^ 0xABCD);
        while let Some(d) = game.pending() {
            let at = rng.below(d.options.len());
            game.apply(at);
            steps += 1;
            assert!(steps < 100_000, "game {seed} does not end");

            let in_hands: usize = game.players.iter().map(|p| p.hand.len()).sum();
            let on_boards: usize = game.players.iter().map(|p| p.board.num_birds()).sum();
            let tucked: u32 = game.players.iter().map(|p| p.board.tucked()).sum();
            assert_eq!(
                game.deck.len()
                    + game.discard.len()
                    + game.tray.len()
                    + game.draft_pool.len()
                    + in_hands
                    + on_boards
                    + tucked as usize,
                BIRDS.len(),
                "cards are conserved (seed {seed}, step {steps})"
            );
            assert!(!game.feeder.is_empty() && game.feeder.len() <= 5);
            for p in &game.players {
                for slot in p.board.birds() {
                    assert!(slot.eggs <= BIRDS[slot.card as usize].nest_size);
                }
            }
        }
        assert!(game.is_over());
        assert_eq!(game.scores().len(), n);
    }
}

#[test]
fn the_log_accounts_for_every_change_in_a_whole_game() {
    use wingspan_core::log::LogEvent;
    // Replay random games with logging on and check the events against the final state.
    for seed in 0..40 {
        let mut game = Game::start(2 + (seed % 3) as usize, GoalBoard::Green, seed);
        game.enable_log();
        let mut rng = wingspan_core::rng::Rng::new(seed ^ 0xABC);
        let n = game.players.len();
        let mut eggs = vec![0i64; n];
        let mut played = vec![0usize; n];
        let mut round_scored = 0;
        while let Some(d) = game.pending() {
            let i = rng.below(d.options.len());
            game.apply(i);
            for e in game.take_log() {
                match e {
                    LogEvent::EggsLaid { player, n, .. } => eggs[player as usize] += n as i64,
                    LogEvent::EggsLost { player, n, .. } => eggs[player as usize] -= n as i64,
                    LogEvent::Played { player, .. } => played[player as usize] += 1,
                    LogEvent::RoundScored { .. } => round_scored += 1,
                    _ => {}
                }
            }
        }
        for (p, player) in game.players.iter().enumerate() {
            assert_eq!(eggs[p], player.board.eggs() as i64, "eggs, seed {seed}, player {p}");
            assert_eq!(played[p], player.board.num_birds(), "birds, seed {seed}, player {p}");
        }
        assert_eq!(round_scored, 4, "seed {seed}");
    }
}

#[test]
fn clones_of_a_game_do_not_log() {
    let mut game = Game::start(2, GoalBoard::Green, 1);
    game.enable_log();
    assert!(game.log.is_some());
    assert!(game.clone().log.is_none());
}
