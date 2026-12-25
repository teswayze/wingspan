use std::collections::HashSet;

use wingspan_bots::mcts::{Config, clumps, search};
use wingspan_bots::world::{make_worlds, num_worlds};
use wingspan_core::cards::BIRDS;
use wingspan_core::decision::{Action, Choice};
use wingspan_core::score::GoalBoard;
use wingspan_core::state::{Game, Phase, TurnStage};
use wingspan_core::types::{FoodCost, Habitat};

/// Skip setup: everyone keeps what they were dealt except the food, and seat 0 is to move.
fn in_play(num_players: usize, seed: u64) -> Game {
    let mut game = Game::new(num_players, GoalBoard::Green, seed);
    for p in game.players.iter_mut() {
        p.food = [0; 5];
        p.bonus.truncate(1);
    }
    game.phase = Phase::Playing;
    game.stage = TurnStage::Start;
    game.first = 0;
    game.advance();
    game
}

#[test]
fn every_unseen_card_is_on_top_of_the_deck_once_per_block() {
    let game = in_play(3, 5);
    let n = game.deck.len() + game.players[1].hand.len() + game.players[2].hand.len();
    let worlds = make_worlds(&game, 0, 1, 9);
    assert_eq!(worlds.len(), n);
    assert_eq!(num_worlds(&game, 0, 1), n);
    let tops: HashSet<u8> = worlds.iter().map(|w| *w.deck.last().unwrap()).collect();
    assert_eq!(tops.len(), n, "each card tops the deck exactly once");
    // Every card sits in each opponent's hand in exactly as many worlds as the hand has cards (one per slot).
    let card = *tops.iter().next().unwrap();
    for seat in [1, 2] {
        let held = worlds.iter().filter(|w| w.players[seat].hand.contains(card)).count();
        assert_eq!(held, game.players[seat].hand.len());
    }
}

#[test]
fn worlds_keep_what_the_player_can_see() {
    let game = in_play(3, 8);
    let worlds = make_worlds(&game, 0, 100, 4);
    assert!(worlds.len() >= 100);
    let mut unseen: Vec<u8> = game.deck.to_vec();
    unseen.extend(game.players[1].hand.iter());
    unseen.extend(game.players[2].hand.iter());
    unseen.sort();
    for w in &worlds {
        assert_eq!(w.players[0].hand, game.players[0].hand, "my hand is known");
        assert_eq!(w.tray, game.tray);
        assert_eq!(w.feeder, game.feeder);
        assert_eq!(w.deck.len(), game.deck.len());
        for seat in [1, 2] {
            assert_eq!(w.players[seat].hand.len(), game.players[seat].hand.len());
        }
        let mut cards: Vec<u8> = w.deck.to_vec();
        cards.extend(w.players[1].hand.iter());
        cards.extend(w.players[2].hand.iter());
        cards.sort();
        assert_eq!(cards, unseen, "the same cards, dealt differently");
    }
}

#[test]
fn a_turn_start_has_one_clump_per_distinct_way_to_play_it() {
    let game = in_play(2, 3);
    let found = clumps(&game, 0);
    // Nothing on the board and no food: only "gain food" (pick a die) and "draw" are possible.
    assert!(found.len() >= 2);
    let mut unique = HashSet::new();
    for sequence in &found {
        let mut g = game.clone();
        for &i in sequence {
            g.apply(i);
        }
        assert!(unique.insert(sequence.clone()));
    }
    // Choosing the same die faces twice would be a duplicate: the feeder has at most 6 distinct faces.
    let gain: Vec<_> = found
        .iter()
        .filter(|s| matches!(game.pending().unwrap().options[s[0]], Choice::Action(Action::GainFood)))
        .collect();
    assert!(gain.len() <= 6);
}

#[test]
fn search_prefers_playing_a_free_bird_worth_points() {
    let mut game = in_play(2, 4);
    let card = (0..BIRDS.len() as u8)
        .find(|&c| BIRDS[c as usize].cost == FoodCost::Sum(&[]) && BIRDS[c as usize].habitats == &[Habitat::Forest][..])
        .unwrap();
    game.players[0].hand.insert(card);
    game.restart_turn();
    let config = Config {
        rollout: wingspan_bots::mcts::Rollout::None,
        min_worlds: 20,
        iterations: 30,
        exploration: 10.0,
        max_clumps: 1000,
        shared_tree: true,
    };
    let result = search(&game, &config, 1);
    let best = &result.options[result.best];
    let first = game.pending().unwrap().options[best.sequence[0]];
    assert_eq!(
        first,
        Choice::Action(Action::PlayBird),
        "{:?}",
        result.options.iter().map(|o| o.value).collect::<Vec<_>>()
    );
}

#[test]
fn what_an_opponent_discarded_in_setup_stays_hidden() {
    use wingspan_bots::world::make_worlds;
    let discard_until_seat_one = |pick_last: bool| {
        let mut game = Game::start(2, GoalBoard::Green, 77);
        while game.pending().is_some_and(|d| d.player == 0) {
            let n = game.pending().unwrap().options.len();
            game.apply(if pick_last { n - 1 } else { 0 });
        }
        assert_eq!(game.pending().unwrap().player, 1);
        game
    };
    let (a, b) = (discard_until_seat_one(false), discard_until_seat_one(true));
    assert_ne!(a.players[0].setup_log, b.players[0].setup_log);
    let (wa, wb) = (make_worlds(&a, 1, 50, 5), make_worlds(&b, 1, 50, 5));
    assert_eq!(wa.len(), wb.len());
    for (x, y) in wa.iter().zip(&wb) {
        assert_eq!(x.fingerprint(), y.fingerprint());
    }
    // Every world has the opponent discarded back down to a legal starting hand.
    for w in &wa {
        let p = &w.players[0];
        assert_eq!(p.total_food() + p.hand.len() as u32, 5);
        assert_eq!(p.bonus.len(), 1);
    }
}

#[test]
fn a_rare_kind_of_clump_survives_sampling() {
    // 5000 clumps that start with answer 0 and one that starts with answer 1.
    let mut list: Vec<Vec<usize>> = (0..5000).map(|i| vec![0, i % 7, i]).collect();
    list.push(vec![1, 0, 0]);
    for seed in 0..5 {
        let picked = wingspan_bots::mcts::sample_clumps(list.clone(), 100, 0, &mut wingspan_core::rng::Rng::new(seed));
        assert_eq!(picked.len(), 100);
        assert!(picked.contains(&vec![1, 0, 0]));
        // ... and the crowd is spread over the second decision's seven answers too.
        let sevens: std::collections::HashSet<usize> = picked.iter().filter(|c| c[0] == 0).map(|c| c[1]).collect();
        assert_eq!(sevens.len(), 7);
    }
}
