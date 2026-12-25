//! An optional record of what happens in a game, for showing to people. Off unless `Game::enable_log` is called,
//! so searches (which clone games constantly) pay nothing for it.
//!
//! Events are worked out by comparing the game before and after each small step of the engine, so every event
//! has a single cause, and nothing hidden is recorded beyond what the table could see: cards drawn from the deck
//! and tucked cards are counted, not named.

use arrayvec::ArrayVec;

use crate::decision::{Choice, FoodDie, Prompt};
use crate::engine::Frame;
use crate::score::{Goal, goal_count};
use crate::state::{Game, MAX_PLAYERS, Phase};
use crate::types::{Food, Habitat};

#[derive(Clone, Debug, PartialEq, Eq)]
pub enum LogEvent {
    /// A bird was played (its cost, if any, was logged just before as `FoodLost { paying }` and `EggsLost`).
    Played {
        player: u8,
        card: u8,
        habitat: Habitat,
    },
    Moved {
        player: u8,
        card: u8,
        to: Habitat,
    },
    FoodGained {
        player: u8,
        food: Food,
        n: u8,
    },
    /// Food spent to play a bird (`paying`) or discarded for some other reason.
    FoodLost {
        player: u8,
        food: Food,
        n: u8,
        paying: bool,
    },
    EggsLaid {
        player: u8,
        card: u8,
        n: u8,
    },
    EggsLost {
        player: u8,
        card: u8,
        n: u8,
    },
    Cached {
        player: u8,
        card: u8,
        n: u8,
    },
    Tucked {
        player: u8,
        card: u8,
        n: u8,
    },
    DrewFromDeck {
        player: u8,
        n: u8,
    },
    TookFromTray {
        player: u8,
        card: u8,
    },
    /// A card from the hand went to the discard pile.
    Discarded {
        player: u8,
        card: u8,
    },
    BonusDrawn {
        player: u8,
        n: u8,
    },
    BonusDiscarded {
        player: u8,
        card: u8,
    },
    /// The birdfeeder was refilled; these are all the dice in it now.
    FeederRolled {
        dice: ArrayVec<FoodDie, 5>,
    },
    TrayRefilled {
        cards: ArrayVec<u8, 3>,
    },
    Activated {
        player: u8,
        card: u8,
    },
    Skipped {
        player: u8,
        card: u8,
    },
    /// A predator rolled dice for food (the dice that were not in the birdfeeder).
    HuntRolled {
        player: u8,
        card: u8,
        food: Food,
        dice: ArrayVec<FoodDie, 5>,
        success: bool,
    },
    /// A predator turned over the top card of the deck to see whether its wingspan was small enough.
    HuntRevealed {
        player: u8,
        card: u8,
        revealed: u8,
        success: bool,
    },
    RoundScored {
        round: u8,
        goal: Goal,
        counts: ArrayVec<u32, MAX_PLAYERS>,
        points: ArrayVec<u8, MAX_PLAYERS>,
    },
}

/// The recorded events, if logging is on. Cloning a game does not clone its log (the copy does not log): clones
/// are for searches, and recording events in them would slow every step down.
#[derive(Debug, Default)]
pub struct EventLog(Option<Vec<LogEvent>>);

impl Clone for EventLog {
    fn clone(&self) -> Self {
        EventLog(None)
    }
}

impl std::ops::Deref for EventLog {
    type Target = Option<Vec<LogEvent>>;
    fn deref(&self) -> &Self::Target {
        &self.0
    }
}

impl std::ops::DerefMut for EventLog {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.0
    }
}

/// One bird on a board: card, habitat, eggs, cached food, tucked cards.
type BirdRow = (u8, Habitat, u8, u8, u8);

/// The parts of a game that events are made from.
#[derive(Clone)]
pub(crate) struct Snap {
    food: ArrayVec<[u8; 5], MAX_PLAYERS>,
    hand: ArrayVec<usize, MAX_PLAYERS>,
    bonus: ArrayVec<usize, MAX_PLAYERS>,
    /// (card, habitat, eggs, cached, tucked) for each bird on each board.
    birds: ArrayVec<Vec<BirdRow>, MAX_PLAYERS>,
    goal_points: ArrayVec<usize, MAX_PLAYERS>,
    tray: ArrayVec<u8, 3>,
    feeder: ArrayVec<FoodDie, 5>,
    draft_pool: usize,
    discard: usize,
    bonus_discard: usize,
    round: u8,
}

/// What caused a step: who was acting, and whether food spent was paying for a bird.
pub(crate) struct Cause {
    pub actor: usize,
    pub paying: bool,
    pub setup: bool,
}

impl Cause {
    pub fn of_frame(game: &Game, frame: Frame) -> Cause {
        Cause {
            actor: game.current(),
            paying: matches!(frame, Frame::Pay { .. }),
            setup: matches!(game.phase, Phase::Setup { .. }),
        }
    }

    pub fn of_phase(game: &Game) -> Cause {
        Cause {
            actor: game.current(),
            paying: false,
            setup: matches!(game.phase, Phase::Setup { .. }),
        }
    }

    pub fn of_answer(game: &Game, player: usize, prompt: Prompt) -> Cause {
        Cause {
            actor: player,
            paying: matches!(prompt, Prompt::PayFood { .. }),
            setup: matches!(game.phase, Phase::Setup { .. }) || prompt == Prompt::SetupDiscard,
        }
    }
}

impl Snap {
    pub fn take(game: &Game) -> Snap {
        Snap {
            food: game.players.iter().map(|p| p.food).collect(),
            hand: game.players.iter().map(|p| p.hand.len()).collect(),
            bonus: game.players.iter().map(|p| p.bonus.len()).collect(),
            birds: game
                .players
                .iter()
                .map(|p| {
                    Habitat::ALL
                        .iter()
                        .flat_map(|&h| {
                            p.board
                                .row(h)
                                .iter()
                                .map(move |b| (b.card, h, b.eggs, b.cached, b.tucked))
                        })
                        .collect()
                })
                .collect(),
            goal_points: game.players.iter().map(|p| p.goal_points.len()).collect(),
            tray: game.tray.clone(),
            feeder: game.feeder.clone(),
            draft_pool: game.draft_pool.len(),
            discard: game.discard.len(),
            bonus_discard: game.bonus_discard.len(),
            round: game.round,
        }
    }
}

impl Game {
    /// Start recording events (see [`LogEvent`]).
    pub fn enable_log(&mut self) {
        self.log.get_or_insert_with(Vec::new);
    }

    /// The events recorded since the last call.
    pub fn take_log(&mut self) -> Vec<LogEvent> {
        self.log.as_mut().map(std::mem::take).unwrap_or_default()
    }

    pub(crate) fn snap(&self) -> Option<Snap> {
        self.log.is_some().then(|| Snap::take(self))
    }

    pub(crate) fn note(&mut self, event: LogEvent) {
        if let Some(log) = self.log.as_mut() {
            log.push(event);
        }
    }

    /// Record what changed between `before` and now.
    pub(crate) fn log_diff(&mut self, before: &Snap, cause: &Cause) {
        if cause.setup {
            return;
        }
        let after = Snap::take(self);
        let mut events = vec![];
        let actor = cause.actor as u8;
        let mut new_discards: Vec<u8> = self.discard[before.discard.min(self.discard.len())..].to_vec();
        new_discards.reverse();

        // Cards leaving the tray or the draft go to whoever is acting, if their hand grew; otherwise the tray was
        // cleared at the end of a round, which the "refilled" event covers.
        let taken: Vec<u8> = before
            .tray
            .iter()
            .copied()
            .filter(|c| !after.tray.contains(c))
            .collect();
        let growth = after.hand[cause.actor].saturating_sub(before.hand[cause.actor]);
        let mut from_shared = (taken.len() + before.draft_pool.saturating_sub(after.draft_pool)).min(growth);
        for &card in taken.iter().take(from_shared) {
            events.push(LogEvent::TookFromTray { player: actor, card });
        }

        for p in 0..self.players.len() {
            let pl = p as u8;
            for f in Food::ALL {
                let (b, a) = (before.food[p][f as usize], after.food[p][f as usize]);
                if a > b {
                    events.push(LogEvent::FoodGained {
                        player: pl,
                        food: f,
                        n: a - b,
                    });
                } else if a < b {
                    events.push(LogEvent::FoodLost {
                        player: pl,
                        food: f,
                        n: b - a,
                        paying: cause.paying,
                    });
                }
            }
            for &(card, habitat, eggs, cached, tucked) in &after.birds[p] {
                match before.birds[p].iter().find(|b| b.0 == card) {
                    None => {
                        events.push(LogEvent::Played {
                            player: pl,
                            card,
                            habitat,
                        });
                    }
                    Some(&(_, was, e, c, t)) => {
                        if was != habitat {
                            events.push(LogEvent::Moved {
                                player: pl,
                                card,
                                to: habitat,
                            });
                        }
                        if eggs > e {
                            events.push(LogEvent::EggsLaid {
                                player: pl,
                                card,
                                n: eggs - e,
                            });
                        } else if eggs < e {
                            events.push(LogEvent::EggsLost {
                                player: pl,
                                card,
                                n: e - eggs,
                            });
                        }
                        if cached > c {
                            events.push(LogEvent::Cached {
                                player: pl,
                                card,
                                n: cached - c,
                            });
                        }
                        if tucked > t {
                            events.push(LogEvent::Tucked {
                                player: pl,
                                card,
                                n: tucked - t,
                            });
                        }
                    }
                }
            }
            // The hand: grew from the tray or the deck, or shrank by playing, tucking or discarding.
            let played = after.birds[p].len().saturating_sub(before.birds[p].len());
            let tucked: usize = after.birds[p]
                .iter()
                .map(|b| {
                    let was = before.birds[p].iter().find(|x| x.0 == b.0).map_or(0, |x| x.4);
                    b.4.saturating_sub(was) as usize
                })
                .sum();
            let (hb, ha) = (before.hand[p], after.hand[p]);
            if ha > hb {
                let mut grew = ha - hb;
                if p == cause.actor {
                    let shared = grew.min(from_shared);
                    grew -= shared;
                    from_shared -= shared;
                }
                if grew > 0 {
                    events.push(LogEvent::DrewFromDeck {
                        player: pl,
                        n: grew as u8,
                    });
                }
            } else if hb > ha + played + tucked {
                for _ in 0..hb - ha - played - tucked {
                    if let Some(card) = new_discards.pop() {
                        events.push(LogEvent::Discarded { player: pl, card });
                    }
                }
            }
            if after.bonus[p] > before.bonus[p] {
                events.push(LogEvent::BonusDrawn {
                    player: pl,
                    n: (after.bonus[p] - before.bonus[p]) as u8,
                });
            } else if after.bonus[p] < before.bonus[p] {
                for &card in &self.bonus_discard[before.bonus_discard.min(self.bonus_discard.len())..] {
                    events.push(LogEvent::BonusDiscarded { player: pl, card });
                }
            }
        }

        let added: Vec<FoodDie> = after
            .feeder
            .iter()
            .copied()
            .filter(|d| !before.feeder.contains(d))
            .collect();
        if after.feeder.len() > before.feeder.len() || !added.is_empty() {
            events.push(LogEvent::FeederRolled {
                dice: after.feeder.clone(),
            });
        }

        let mut tray_new: ArrayVec<u8, 3> = after
            .tray
            .iter()
            .copied()
            .filter(|c| !before.tray.contains(c))
            .collect();
        if !tray_new.is_empty() {
            events.push(LogEvent::TrayRefilled {
                cards: std::mem::take(&mut tray_new),
            });
        }

        if self
            .players
            .iter()
            .enumerate()
            .any(|(p, pl)| pl.goal_points.len() > before.goal_points[p])
        {
            let round = before.round;
            let goal = self.goals[round as usize - 1];
            events.push(LogEvent::RoundScored {
                round,
                goal,
                counts: self.players.iter().map(|p| goal_count(goal, &p.board)).collect(),
                points: self.players.iter().map(|p| *p.goal_points.last().unwrap()).collect(),
            });
        }
        if let Some(log) = self.log.as_mut() {
            log.extend(events);
        }
    }

    /// Record the answer to an "activate this power?" question.
    pub(crate) fn note_activation(&mut self, player: usize, prompt: Prompt, choice: Choice) {
        if let Prompt::Activate(card) = prompt {
            let player = player as u8;
            self.note(match choice {
                Choice::Yes => LogEvent::Activated { player, card },
                _ => LogEvent::Skipped { player, card },
            });
        }
    }
}
