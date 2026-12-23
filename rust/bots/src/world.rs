//! Worlds: complete games consistent with what one player can see, with the hidden cards dealt out in a
//! stratified way. Everything unseen (the bird deck and the opponents' hands) is shuffled into one pool of N
//! cards; each block of N worlds reads one shuffle rotated by 0, 1, .., N-1 places. Across a block every card
//! is therefore on top of the deck exactly once, and in each slot of each opponent's hand exactly once. The
//! same is done for the bonus cards.

use wingspan_core::rng::Rng;
use wingspan_core::set::BirdSet;
use wingspan_core::state::Game;

/// What `me` cannot see, as a base position plus the pools of unseen cards.
///
/// Setup discards are made in secret, so while setup is still going on what the other players have already
/// discarded must not inform the search: each such opponent is put back to their full starting deal (their
/// discards are re-made at random in every world, see `redo_setup`). Once setup is over the discards are public
/// and nothing is hidden beyond the usual hands and deck.
struct Unseen {
    base: Game,
    pool: Vec<u8>,
    bonus_pool: Vec<u8>,
    /// Opponents whose setup discards must be redone in each world.
    redo: Vec<usize>,
}

fn unseen(game: &Game, me: usize) -> Unseen {
    use wingspan_core::decision::Choice;
    use wingspan_core::state::Phase;
    let mut base = game.clone();
    let mut redo = vec![];
    if matches!(game.phase, Phase::Setup { .. }) {
        for seat in (0..game.players.len()).filter(|&s| s != me) {
            let log = game.players[seat].setup_log.clone();
            if log.is_empty() {
                continue;
            }
            redo.push(seat);
            base.players[seat].food = [1; 5];
            for choice in log {
                match choice {
                    Choice::Bird(card) => {
                        base.players[seat].hand.insert(card);
                        base.discard.retain(|c| *c != card);
                    }
                    Choice::Bonus(card) => {
                        base.players[seat].bonus.push(card);
                        base.bonus_discard.retain(|c| *c != card);
                    }
                    _ => {}
                }
            }
            base.players[seat].bonus.sort();
        }
    }
    let mut pool: Vec<u8> = base.deck.to_vec();
    let mut bonus_pool: Vec<u8> = base.bonus_deck.to_vec();
    for (seat, p) in base.players.iter().enumerate() {
        if seat != me {
            pool.extend(p.hand.iter());
            bonus_pool.extend(p.bonus.iter().copied());
        }
    }
    Unseen {
        base,
        pool,
        bonus_pool,
        redo,
    }
}

/// During setup, make each of `seats` discard back down at random, as an unseen opponent might have.
fn redo_setup(world: &mut Game, seats: &[usize], rng: &mut Rng) {
    for &seat in seats {
        loop {
            let player = &world.players[seat];
            let foods: Vec<usize> = (0..5).filter(|&f| player.food[f] > 0).collect();
            let birds: Vec<u8> = player.hand.iter().collect();
            if player.total_food() + birds.len() as u32 <= 5 {
                break;
            }
            let pick = rng.below(foods.len() + birds.len());
            if pick < foods.len() {
                world.players[seat].food[foods[pick]] -= 1;
            } else {
                let card = birds[pick - foods.len()];
                world.players[seat].hand.remove(card);
                world.discard.push(card);
            }
        }
        while world.players[seat].bonus.len() > 1 {
            let at = rng.below(world.players[seat].bonus.len());
            let card = world.players[seat].bonus.remove(at);
            world.bonus_discard.push(card);
        }
    }
}

/// The number of worlds to use: the smallest multiple of the unseen pool size that reaches `at_least`.
pub fn num_worlds(game: &Game, me: usize, at_least: usize) -> usize {
    let n = unseen(game, me).pool.len().max(1);
    n * at_least.div_ceil(n)
}

/// Deal `at_least` or more worlds (a whole number of blocks) as seen by `me`.
pub fn make_worlds(game: &Game, me: usize, at_least: usize, seed: u64) -> Vec<Game> {
    let mut rng = Rng::new(seed);
    let Unseen {
        base,
        mut pool,
        mut bonus_pool,
        redo,
    } = unseen(game, me);
    let n = pool.len();
    if n == 0 {
        return vec![game.clone()];
    }
    let blocks = at_least.div_ceil(n);
    let mut worlds = Vec::with_capacity(n * blocks);
    for _ in 0..blocks {
        rng.shuffle(&mut pool);
        rng.shuffle(&mut bonus_pool);
        for shift in 0..n {
            let mut world = base.clone();
            deal(&mut world, me, &pool, shift, false);
            if !bonus_pool.is_empty() {
                deal(&mut world, me, &bonus_pool, shift % bonus_pool.len(), true);
            }
            redo_setup(&mut world, &redo, &mut rng);
            let world_seed = rng.next_u64();
            world.world_seed = Some(world_seed);
            world.rng = Rng::new(world_seed);
            worlds.push(world);
        }
    }
    worlds
}

/// Deal a rotation of `pool` to the opponents' hands (or bonus cards), then to the deck, top first.
fn deal(world: &mut Game, me: usize, pool: &[u8], shift: usize, bonus: bool) {
    let n = pool.len();
    let mut at = 0;
    let take = |at: &mut usize| {
        let card = pool[(shift + *at) % n];
        *at += 1;
        card
    };
    for seat in 0..world.players.len() {
        if seat == me {
            continue;
        }
        if bonus {
            let count = world.players[seat].bonus.len();
            for slot in 0..count {
                world.players[seat].bonus[slot] = take(&mut at);
            }
        } else {
            let count = world.players[seat].hand.len();
            let mut hand = BirdSet::default();
            for _ in 0..count {
                hand.insert(take(&mut at));
            }
            world.players[seat].hand = hand;
        }
    }
    let rest: Vec<u8> = (at..n).map(|_| take(&mut at)).collect();
    // `pop` takes the top card, so the top of the deck is the last element.
    if bonus {
        world.bonus_deck.clear();
        world.bonus_deck.extend(rest.into_iter().rev());
    } else {
        world.deck.clear();
        world.deck.extend(rest.into_iter().rev());
    }
}
