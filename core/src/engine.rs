//! The game as a state machine. `advance` runs forced moves until a decision is pending (or the game is over);
//! `apply` answers the pending decision. What a direct-style engine keeps on the call stack lives in `frames`.
//!
//! A frame is one step of work on the stack. Frames that ask a single question pop themselves when it is
//! answered; others count down their own work in `stage`/`left`. To run A then B, push B and then A.
//! Powers run for a `seat` (pink powers belong to players who are not taking the turn).

use arrayvec::ArrayVec;

use crate::cards::BIRDS;
use crate::decision::*;
use crate::rng::Rng;
use crate::score::{goal_count, goal_points};
use crate::state::{Game, NUM_ROUNDS, Phase, TurnStage};
use crate::types::{BirdSlot, Color, CostItem, Food, FoodCost, Habitat, NestType, Power};

/// Where food from the feeder goes.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Dest {
    /// Into the player's supply, and counted as gained by the gain-food action (pink powers watch that).
    Action,
    Hand,
    /// Into the supply, unless the player chooses to cache it on this bird.
    MaybeCache(Slot),
}

/// Birds an egg may not go on.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Excl {
    No,
    Slot(Slot),
    /// The bird that received the first egg of an "all players lay" power.
    First,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub(crate) enum Event {
    LayEggs,
    Hunt,
    BirdPlayed(Habitat),
    FoodGained(Food),
}

fn pink_matches(power: Power, event: Event) -> bool {
    match (power, event) {
        (Power::BroodParasite(_), Event::LayEggs) | (Power::Scavenge, Event::Hunt) => true,
        (Power::OtherPlaysBirdGainFood { habitat, .. }, Event::BirdPlayed(h))
        | (Power::OtherPlaysBirdTuck(habitat), Event::BirdPlayed(h)) => habitat == h,
        (Power::OtherGainsFoodCache(f), Event::FoodGained(g)) => f == g,
        _ => false,
    }
}

#[derive(Clone, Copy, Debug, Hash)]
pub(crate) enum Frame {
    // The four actions (for the player whose turn it is).
    GainFood {
        stage: u8,
        left: u8,
    },
    LayEggs {
        stage: u8,
        left: u8,
    },
    DrawCards {
        stage: u8,
        left: u8,
    },
    PlayBird {
        stage: u8,
        card: u8,
        habitat: Habitat,
        forced: bool,
    },
    Pay {
        stage: u8,
        card: u8,
        left: u8,
        restrict: u8,
    },
    // Steps shared by actions and powers.
    Feeder {
        stage: u8,
        seat: u8,
        restrict: u8,
        dest: Dest,
    },
    TakeAll {
        stage: u8,
        seat: u8,
        food: Food,
    },
    LayEgg {
        seat: u8,
        nest: NestType,
        exclude: Excl,
        record: bool,
    },
    DiscardEgg {
        seat: u8,
        exclude: Option<Slot>,
    },
    DiscardFood {
        seat: u8,
    },
    DiscardBird {
        seat: u8,
    },
    DrawCard {
        seat: u8,
    },
    Tuck {
        seat: u8,
        target: Slot,
    },
    GainSupply {
        seat: u8,
        mask: u8,
        left: u8,
    },
    Trade {
        stage: u8,
        seat: u8,
        give: Food,
    },
    // Powers and what triggers them.
    BrownRow {
        seat: u8,
        habitat: Habitat,
        next: i8,
    },
    Pink {
        event: Event,
        off: u8,
        cell: u8,
    },
    Power {
        seat: u8,
        slot: Slot,
    },
    Move {
        seat: u8,
        slot: Slot,
    },
    Repeat {
        seat: u8,
        slot: Slot,
        hunt_only: bool,
    },
    Draft {
        start: u8,
        i: u8,
    },
    BonusKeep {
        seat: u8,
    },
    ChooseFirst {
        seat: u8,
    },
}

type Options = ArrayVec<Choice, MAX_OPTIONS>;

impl Game {
    /// Run until a decision is pending or the game is over.
    pub fn advance(&mut self) {
        while self.pending.is_none() && self.phase != Phase::Over {
            let before = self.snap();
            let frame = self.frames.last().copied();
            let cause = frame.map(|f| crate::log::Cause::of_frame(self, f));
            match frame {
                Some(frame) => self.step_frame(frame),
                None => self.step_phase(),
            }
            if let Some(before) = before {
                let cause = cause.unwrap_or_else(|| crate::log::Cause::of_phase(self));
                self.log_diff(&before, &cause);
            }
        }
    }

    /// Answer the pending decision with an index into its options, then run on to the next one.
    pub fn apply(&mut self, index: usize) {
        let decision = self.pending.take().expect("no decision is pending");
        let choice = decision.options[index];
        let before = self.snap();
        self.resolve(decision.player as usize, decision.prompt, choice);
        if let Some(before) = before {
            let cause = crate::log::Cause::of_answer(self, decision.player as usize, decision.prompt);
            self.note_activation(decision.player as usize, decision.prompt, choice);
            self.log_diff(&before, &cause);
        }
        self.advance();
    }

    /// Start a new game and run to its first decision.
    pub fn start(num_players: usize, goal_board: crate::score::GoalBoard, seed: u64) -> Game {
        let mut game = Game::new(num_players, goal_board, seed);
        game.advance();
        game
    }

    /// Re-evaluate the start of the current turn. For tests that edit a position by hand.
    pub fn restart_turn(&mut self) {
        self.frames.clear();
        self.pending = None;
        self.stage = TurnStage::Start;
        self.advance();
    }

    /// Activate the power of the bird at `slot` for `seat`, as if its owner had chosen to. For tests that set up
    /// a position by hand; it abandons whatever was pending.
    pub fn run_power(&mut self, seat: usize, slot: Slot) {
        self.frames.clear();
        self.pending = None;
        self.stage = TurnStage::Acting;
        self.push(Frame::Power { seat: seat as u8, slot });
        self.advance();
    }

    fn offer(&mut self, player: usize, prompt: Prompt, options: Options) {
        assert!(!options.is_empty(), "{prompt:?} offered with no options");
        if options.len() == 1 {
            self.resolve(player, prompt, options[0]);
        } else {
            self.pending = Some(Decision {
                player: player as u8,
                prompt,
                options,
            });
        }
    }

    fn yes_no() -> Options {
        [Choice::Yes, Choice::No].into_iter().collect()
    }

    fn top(&mut self) -> &mut Frame {
        self.frames.last_mut().expect("a frame is running")
    }

    fn push(&mut self, frame: Frame) {
        self.frames.push(frame);
    }

    fn pop(&mut self) {
        self.frames.pop();
    }

    fn slots_where(&self, seat: usize, test: impl Fn(Slot, &BirdSlot) -> bool) -> Options {
        let board = &self.players[seat].board;
        let mut options = Options::new();
        for habitat in Habitat::ALL {
            for (index, bird) in board.row(habitat).iter().enumerate() {
                let slot = Slot {
                    habitat,
                    index: index as u8,
                };
                if test(slot, bird) {
                    options.push(Choice::Slot(slot));
                }
            }
        }
        options
    }

    fn bird_at(&self, seat: usize, slot: Slot) -> &BirdSlot {
        &self.players[seat].board.rows[slot.habitat as usize][slot.index as usize]
    }

    fn bird_at_mut(&mut self, seat: usize, slot: Slot) -> &mut BirdSlot {
        &mut self.players[seat].board.rows[slot.habitat as usize][slot.index as usize]
    }

    fn has_space_for_egg(&self, seat: usize) -> bool {
        self.players[seat].board.birds().any(crate::power::has_room)
    }

    // --- Phase level -------------------------------------------------------------------------------------------

    fn step_phase(&mut self) {
        match (self.phase, self.stage) {
            (Phase::Setup { seat }, _) => self.step_setup(seat as usize),
            (Phase::Playing, TurnStage::Start) => self.start_turn(),
            (Phase::Playing, TurnStage::Acting) => self.end_turn(),
            (Phase::Over, _) => {}
        }
    }

    fn step_setup(&mut self, seat: usize) {
        if seat == self.players.len() {
            self.chance_count += 1;
            self.first = self.rng.below(self.players.len()) as u8;
            self.phase = Phase::Playing;
            self.stage = TurnStage::Start;
            return;
        }
        let player = &self.players[seat];
        let mut options = Options::new();
        if player.total_food() + player.hand.len() as u32 > 5 {
            options.extend(Game::distinct_foods(&player.food).map(Choice::Food));
            options.extend(player.hand.iter().map(Choice::Bird));
        }
        if player.bonus.len() > 1 {
            let mut bonus = player.bonus.clone();
            bonus.sort();
            options.extend(bonus.into_iter().map(Choice::Bonus));
        }
        if options.is_empty() {
            self.phase = Phase::Setup { seat: seat as u8 + 1 };
        } else {
            self.offer(seat, Prompt::SetupDiscard, options);
        }
    }

    fn start_turn(&mut self) {
        if let Some(seed) = self.world_seed {
            self.rng = Rng::new(seed.wrapping_add(self.round as u64 * 1_000_003 + self.turn as u64));
        }
        let seat = self.current();
        for slot in self.players[seat].board.rows.iter_mut().flatten() {
            slot.pink_ready = false;
        }
        let player = &self.players[seat];
        let mut options = Options::new();
        if player.hand.iter().any(|c| player.can_play(c)) {
            options.push(Choice::Action(Action::PlayBird));
        }
        options.push(Choice::Action(Action::GainFood));
        if player.board.num_birds() > 0 {
            options.push(Choice::Action(Action::LayEggs));
        }
        options.push(Choice::Action(Action::DrawCards));
        self.stage = TurnStage::Acting;
        self.offer(seat, Prompt::ChooseAction, options);
    }

    fn end_turn(&mut self) {
        let seat = self.current();
        if self.players[seat].end_of_turn_discards > 0 {
            self.players[seat].end_of_turn_discards -= 1;
            if !self.players[seat].hand.is_empty() {
                self.push(Frame::DiscardBird { seat: seat as u8 });
            }
            return;
        }
        self.players[seat].actions_left -= 1;
        self.refill_tray();
        for slot in self.players[seat].board.rows.iter_mut().flatten() {
            slot.pink_ready = true;
        }
        self.turn += 1;
        self.stage = TurnStage::Start;
        if self.turn as usize == self.players.len() * (9 - self.round as usize) {
            self.end_round();
        }
    }

    fn end_round(&mut self) {
        let goal = self.goals[self.round as usize - 1];
        let counts: ArrayVec<u32, 5> = self.players.iter().map(|p| goal_count(goal, &p.board)).collect();
        let points = goal_points(self.goal_board, self.round, &counts);
        for (player, points) in self.players.iter_mut().zip(points) {
            player.goal_points.push(points as u8);
        }
        if self.round == NUM_ROUNDS {
            self.phase = Phase::Over;
            return;
        }
        self.first = ((self.first as usize + 1) % self.players.len()) as u8;
        let tray = std::mem::take(&mut self.tray);
        self.discard.extend(tray);
        self.refill_tray();
        self.round += 1;
        self.turn = 0;
        for player in self.players.iter_mut() {
            player.actions_left = 9 - self.round;
        }
    }

    // --- Frames ------------------------------------------------------------------------------------------------

    fn step_frame(&mut self, frame: Frame) {
        let turn_seat = self.current();
        match frame {
            Frame::GainFood { stage: 0, left } => {
                if left > 0 {
                    *self.top() = Frame::GainFood {
                        stage: 0,
                        left: left - 1,
                    };
                    self.push(Frame::Feeder {
                        stage: 0,
                        seat: turn_seat as u8,
                        restrict: ANY_FOOD,
                        dest: Dest::Action,
                    });
                } else {
                    *self.top() = Frame::GainFood { stage: 1, left };
                }
            }
            Frame::GainFood { stage: 1, left } => {
                *self.top() = Frame::GainFood { stage: 3, left };
                let player = &self.players[turn_seat];
                if player.board.row(Habitat::Forest).len() % 2 == 1 && !player.hand.is_empty() {
                    *self.top() = Frame::GainFood { stage: 2, left };
                    self.offer(turn_seat, Prompt::DiscardBirdForFood, Self::yes_no());
                }
            }
            Frame::GainFood { stage: 3, left } => {
                *self.top() = Frame::GainFood { stage: 4, left };
                self.push(Frame::BrownRow {
                    seat: turn_seat as u8,
                    habitat: Habitat::Forest,
                    next: self.players[turn_seat].board.row(Habitat::Forest).len() as i8 - 1,
                });
                for food in Food::ALL.into_iter().rev() {
                    if self.gained_mask >> food as u8 & 1 == 1 {
                        self.push(Frame::Pink {
                            event: Event::FoodGained(food),
                            off: 1,
                            cell: 0,
                        });
                    }
                }
            }
            Frame::LayEggs { stage: 0, left } => {
                if left > 0 {
                    *self.top() = Frame::LayEggs {
                        stage: 0,
                        left: left - 1,
                    };
                    self.push(Frame::LayEgg {
                        seat: turn_seat as u8,
                        nest: NestType::None,
                        exclude: Excl::No,
                        record: false,
                    });
                } else {
                    *self.top() = Frame::LayEggs { stage: 1, left };
                }
            }
            Frame::LayEggs { stage: 1, left } => {
                *self.top() = Frame::LayEggs { stage: 3, left };
                let player = &self.players[turn_seat];
                if player.board.row(Habitat::Grassland).len() % 2 == 1
                    && player.total_food() > 0
                    && self.has_space_for_egg(turn_seat)
                {
                    *self.top() = Frame::LayEggs { stage: 2, left };
                    self.offer(turn_seat, Prompt::DiscardFoodForEgg, Self::yes_no());
                }
            }
            Frame::LayEggs { stage: 3, left } => {
                *self.top() = Frame::LayEggs { stage: 4, left };
                self.push(Frame::BrownRow {
                    seat: turn_seat as u8,
                    habitat: Habitat::Grassland,
                    next: self.players[turn_seat].board.row(Habitat::Grassland).len() as i8 - 1,
                });
                self.push(Frame::Pink {
                    event: Event::LayEggs,
                    off: 1,
                    cell: 0,
                });
            }
            Frame::DrawCards { stage: 0, left } => {
                if left > 0 {
                    *self.top() = Frame::DrawCards {
                        stage: 0,
                        left: left - 1,
                    };
                    self.push(Frame::DrawCard { seat: turn_seat as u8 });
                } else {
                    *self.top() = Frame::DrawCards { stage: 1, left };
                }
            }
            Frame::DrawCards { stage: 1, left } => {
                *self.top() = Frame::DrawCards { stage: 3, left };
                let player = &self.players[turn_seat];
                if player.board.row(Habitat::Wetlands).len() % 2 == 1 && player.board.eggs() > 0 {
                    *self.top() = Frame::DrawCards { stage: 2, left };
                    self.offer(turn_seat, Prompt::DiscardEggForCard, Self::yes_no());
                }
            }
            Frame::DrawCards { stage: 3, left } => {
                *self.top() = Frame::DrawCards { stage: 4, left };
                self.push(Frame::BrownRow {
                    seat: turn_seat as u8,
                    habitat: Habitat::Wetlands,
                    next: self.players[turn_seat].board.row(Habitat::Wetlands).len() as i8 - 1,
                });
            }
            Frame::GainFood { stage: 4, .. }
            | Frame::LayEggs { stage: 4, .. }
            | Frame::DrawCards { stage: 4, .. }
            | Frame::PlayBird { stage: 6, .. } => self.pop(),

            Frame::Feeder {
                stage: 0,
                seat,
                restrict,
                dest,
            } => {
                let all_same = self.feeder.iter().all(|&d| d == self.feeder[0]);
                if self.feeder.is_empty() || (all_same && !self.feeder[0].meets(restrict)) {
                    self.reset_feeder();
                } else if all_same {
                    *self.top() = Frame::Feeder {
                        stage: 1,
                        seat,
                        restrict,
                        dest,
                    };
                    let face = self.feeder[0];
                    self.offer(seat as usize, Prompt::ResetFeeder(face), Self::yes_no());
                } else {
                    *self.top() = Frame::Feeder {
                        stage: 2,
                        seat,
                        restrict,
                        dest,
                    };
                }
            }
            Frame::Feeder {
                stage: 2,
                seat,
                restrict,
                dest,
            } => {
                let options: Options = FoodDie::ALL
                    .into_iter()
                    .filter(|d| d.meets(restrict) && self.feeder.contains(d))
                    .map(Choice::Die)
                    .collect();
                if options.is_empty() {
                    self.pop();
                } else {
                    *self.top() = Frame::Feeder {
                        stage: 3,
                        seat,
                        restrict,
                        dest,
                    };
                    self.offer(seat as usize, Prompt::FeederDie, options);
                }
            }
            Frame::TakeAll { stage: 0, seat, food } => {
                let all_same = self.feeder.iter().all(|&d| d == self.feeder[0]);
                let mask = 1 << food as u8;
                if self.feeder.is_empty() || (all_same && !self.feeder[0].meets(mask)) {
                    self.reset_feeder();
                } else if all_same {
                    *self.top() = Frame::TakeAll { stage: 1, seat, food };
                    self.offer(seat as usize, Prompt::ResetInsteadOfTakeAll(food), Self::yes_no());
                } else {
                    *self.top() = Frame::TakeAll { stage: 2, seat, food };
                }
            }
            Frame::TakeAll { stage: 2, seat, food } => {
                let mask = 1 << food as u8;
                let before = self.feeder.len();
                self.feeder.retain(|d| !d.meets(mask));
                self.players[seat as usize].food[food as usize] += (before - self.feeder.len()) as u8;
                if self.feeder.is_empty() {
                    self.reset_feeder();
                }
                self.pop();
            }
            Frame::LayEgg {
                seat, nest, exclude, ..
            } => {
                let first = self.first_laid;
                let options = self.slots_where(seat as usize, |slot, bird| {
                    crate::power::has_room(bird)
                        && crate::power::nest_matches(bird, nest)
                        && match exclude {
                            Excl::No => true,
                            Excl::Slot(s) => s != slot,
                            Excl::First => Some(slot) != first,
                        }
                });
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::LayEggOn, options);
                }
            }
            Frame::DiscardEgg { seat, exclude } => {
                let options = self.slots_where(seat as usize, |slot, bird| bird.eggs > 0 && Some(slot) != exclude);
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::DiscardEggFrom, options);
                }
            }
            Frame::DiscardFood { seat } => {
                let options: Options = Game::distinct_foods(&self.players[seat as usize].food)
                    .map(Choice::Food)
                    .collect();
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::DiscardFood, options);
                }
            }
            Frame::DiscardBird { seat } => {
                let options: Options = self.players[seat as usize].hand.iter().map(Choice::Bird).collect();
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::DiscardBird, options);
                }
            }
            Frame::DrawCard { seat } => {
                let mut tray: ArrayVec<u8, 3> = self.tray.clone();
                tray.sort();
                let mut options: Options = tray.into_iter().map(Choice::Bird).collect();
                if self.can_draw_from_deck() {
                    options.push(Choice::Deck);
                }
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::CardSource, options);
                }
            }
            Frame::Tuck { seat, .. } => {
                let options: Options = self.players[seat as usize].hand.iter().map(Choice::Bird).collect();
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::TuckBird, options);
                }
            }
            Frame::GainSupply { seat, mask, left } => {
                if left == 0 {
                    self.pop();
                } else {
                    let options: Options = Food::ALL
                        .into_iter()
                        .filter(|&f| mask >> f as u8 & 1 == 1)
                        .map(Choice::Food)
                        .collect();
                    self.offer(seat as usize, Prompt::GainFromSupply, options);
                }
            }
            Frame::Trade { stage: 0, seat, .. } => {
                let options: Options = Game::distinct_foods(&self.players[seat as usize].food)
                    .map(Choice::Food)
                    .collect();
                if options.is_empty() {
                    self.pop();
                } else {
                    self.offer(seat as usize, Prompt::TradeAway, options);
                }
            }
            Frame::Trade { stage: 1, seat, give } => {
                let options: Options = Food::ALL.into_iter().filter(|&f| f != give).map(Choice::Food).collect();
                self.offer(seat as usize, Prompt::TradeFor, options);
            }
            Frame::BrownRow { seat, habitat, next } => {
                let mut next = next;
                loop {
                    let row = self.players[seat as usize].board.row(habitat);
                    if next < 0 {
                        self.pop();
                        return;
                    }
                    let index = next as usize;
                    if index < row.len() {
                        let card = row[index].card;
                        let slot = Slot {
                            habitat,
                            index: index as u8,
                        };
                        if BIRDS[card as usize].power.color() == Color::Brown && self.can_activate(seat as usize, slot)
                        {
                            *self.top() = Frame::BrownRow {
                                seat,
                                habitat,
                                next: next - 1,
                            };
                            self.offer(seat as usize, Prompt::Activate(card), Self::yes_no());
                            return;
                        }
                    }
                    next -= 1;
                }
            }
            Frame::Pink { event, off, cell } => {
                let n = self.players.len();
                let (mut off, mut cell) = (off as usize, cell as usize);
                loop {
                    if off >= n {
                        self.pop();
                        return;
                    }
                    if cell >= 15 {
                        off += 1;
                        cell = 0;
                        continue;
                    }
                    let seat = (turn_seat + off) % n;
                    let slot = Slot {
                        habitat: Habitat::ALL[cell / 5],
                        index: (cell % 5) as u8,
                    };
                    let row = self.players[seat].board.row(slot.habitat);
                    if (slot.index as usize) < row.len() {
                        let bird = row[slot.index as usize];
                        let power = BIRDS[bird.card as usize].power;
                        if bird.pink_ready
                            && power.color() == Color::Pink
                            && pink_matches(power, event)
                            && self.can_activate(seat, slot)
                        {
                            *self.top() = Frame::Pink {
                                event,
                                off: off as u8,
                                cell: cell as u8 + 1,
                            };
                            self.offer(seat, Prompt::Activate(bird.card), Self::yes_no());
                            return;
                        }
                    }
                    cell += 1;
                }
            }
            Frame::Power { seat, slot } => {
                self.pop();
                self.begin_power(seat as usize, slot);
            }
            Frame::Move { seat, slot } => {
                let options: Options = self
                    .move_targets(seat as usize, slot)
                    .into_iter()
                    .map(Choice::Habitat)
                    .collect();
                let card = self.bird_at(seat as usize, slot).card;
                self.offer(seat as usize, Prompt::MoveTo(card), options);
            }
            Frame::Repeat { seat, slot, hunt_only } => {
                let options: Options = self
                    .repeatable(seat as usize, slot.habitat, hunt_only)
                    .into_iter()
                    .map(Choice::Slot)
                    .collect();
                self.offer(seat as usize, Prompt::RepeatPower, options);
            }
            Frame::Draft { start, i } => {
                let n = self.players.len();
                if i as usize > n {
                    self.pop();
                } else {
                    let seat = (start as usize + i as usize) % n;
                    let mut pool = self.draft_pool.clone();
                    pool.sort();
                    let options: Options = pool.into_iter().map(Choice::Bird).collect();
                    self.offer(seat, Prompt::DraftPick, options);
                }
            }
            Frame::BonusKeep { seat } => {
                let mut pool = self.bonus_pool.clone();
                pool.sort();
                let options: Options = pool.into_iter().map(Choice::Bonus).collect();
                self.offer(seat as usize, Prompt::KeepBonus, options);
            }
            Frame::ChooseFirst { seat } => {
                let options: Options = (0..self.players.len() as u8).map(Choice::Player).collect();
                self.offer(seat as usize, Prompt::ChooseFirstEater, options);
            }

            Frame::PlayBird {
                stage: 0,
                habitat,
                forced,
                ..
            } => {
                let player = &self.players[turn_seat];
                let options: Options = if forced {
                    self.additional_birds(turn_seat, habitat)
                        .into_iter()
                        .map(Choice::Bird)
                        .collect()
                } else {
                    player
                        .hand
                        .iter()
                        .filter(|&c| player.can_play(c))
                        .map(Choice::Bird)
                        .collect()
                };
                self.offer(turn_seat, Prompt::ChooseBirdToPlay, options);
            }
            Frame::PlayBird { stage: 1, card, .. } => {
                let board = &self.players[turn_seat].board;
                let options: Options = BIRDS[card as usize]
                    .habitats
                    .iter()
                    .copied()
                    .filter(|&h| board.can_play(h))
                    .map(Choice::Habitat)
                    .collect();
                self.offer(turn_seat, Prompt::ChooseHabitat(card), options);
            }
            Frame::PlayBird {
                stage: 2,
                card,
                habitat,
                forced,
            } => {
                *self.top() = Frame::PlayBird {
                    stage: 3,
                    card,
                    habitat,
                    forced,
                };
                self.push(Frame::Pay {
                    stage: 0,
                    card,
                    left: 0,
                    restrict: 0,
                });
            }
            Frame::PlayBird {
                stage: 3,
                card,
                habitat,
                forced,
            } => {
                *self.top() = Frame::PlayBird {
                    stage: 4,
                    card,
                    habitat,
                    forced,
                };
                let n = self.players[turn_seat].board.row(habitat).len();
                for _ in 0..(n >= 1) as usize + (n >= 3) as usize {
                    self.push(Frame::DiscardEgg {
                        seat: turn_seat as u8,
                        exclude: None,
                    });
                }
            }
            Frame::PlayBird {
                stage: 4,
                card,
                habitat,
                forced,
            } => {
                let player = &mut self.players[turn_seat];
                player.hand.remove(card);
                player.board.place(habitat, card);
                *self.top() = Frame::PlayBird {
                    stage: 5,
                    card,
                    habitat,
                    forced,
                };
                self.push(Frame::Pink {
                    event: Event::BirdPlayed(habitat),
                    off: 1,
                    cell: 0,
                });
            }
            Frame::PlayBird {
                stage: 5,
                card,
                habitat,
                forced,
            } => {
                *self.top() = Frame::PlayBird {
                    stage: 6,
                    card,
                    habitat,
                    forced,
                };
                let slot = Slot {
                    habitat,
                    index: self.players[turn_seat].board.row(habitat).len() as u8 - 1,
                };
                if BIRDS[card as usize].power.color() == Color::White && self.can_activate(turn_seat, slot) {
                    self.offer(turn_seat, Prompt::Activate(card), Self::yes_no());
                }
            }
            Frame::Pay { stage: 0, card, .. } => self.begin_payment(turn_seat, card),
            Frame::Pay {
                stage: 1,
                left,
                restrict,
                ..
            } => {
                let player = &mut self.players[turn_seat];
                if left == 0 {
                    self.pop();
                } else if restrict == ANY_FOOD && player.total_food() == left as u32 {
                    player.food = [0; 5];
                    self.pop();
                } else {
                    let options: Options = Game::distinct_foods(&player.food)
                        .filter(|&f| restrict >> f as u8 & 1 == 1)
                        .map(Choice::Food)
                        .collect();
                    self.offer(turn_seat, Prompt::PayFood { left }, options);
                }
            }
            other => unreachable!("frame {other:?} has no step (a decision should be pending)"),
        }
    }

    /// Pay the matching part of a cost straight away; what is left over is chosen one food at a time.
    fn begin_payment(&mut self, seat: usize, card: u8) {
        let player = &mut self.players[seat];
        let (left, restrict) = match BIRDS[card as usize].cost {
            FoodCost::Sum(items) => {
                let mut wilds = 0;
                for item in items {
                    match item {
                        CostItem::Wild => wilds += 1,
                        CostItem::Of(f) if player.food[*f as usize] > 0 => player.food[*f as usize] -= 1,
                        CostItem::Of(_) => wilds += 2,
                    }
                }
                (wilds, ANY_FOOD)
            }
            FoodCost::Union(foods) => {
                if foods.iter().any(|f| player.food[*f as usize] > 0) {
                    (1, foods.iter().fold(0, |mask, f| mask | 1 << *f as u8))
                } else {
                    (2, ANY_FOOD)
                }
            }
        };
        *self.top() = Frame::Pay {
            stage: 1,
            card,
            left,
            restrict,
        };
    }

    /// Start a power for `seat`. Immediate effects happen now; anything that needs a choice becomes frames.
    fn begin_power(&mut self, seat: usize, slot: Slot) {
        let s = seat as u8;
        let card = self.bird_at(seat, slot).card;
        let power = BIRDS[card as usize].power;
        let lay = |nest, exclude, record| Frame::LayEgg {
            seat: s,
            nest,
            exclude,
            record,
        };
        let feeder = |dest| Frame::Feeder {
            stage: 0,
            seat: s,
            restrict: ANY_FOOD,
            dest,
        };
        match power {
            Power::None => {}
            Power::LayEggOnAnyBird => self.push(lay(NestType::None, Excl::No, false)),
            Power::LayEggOnThisBird => self.bird_at_mut(seat, slot).eggs += 1,
            Power::AllPlayersLayOnNest(nest) => {
                self.first_laid = None;
                let n = self.players.len();
                self.push(lay(nest, Excl::First, false));
                for k in (1..n).rev() {
                    self.push(Frame::LayEgg {
                        seat: ((seat + k) % n) as u8,
                        nest,
                        exclude: Excl::No,
                        record: false,
                    });
                }
                self.push(lay(nest, Excl::No, true));
            }
            Power::TuckAndDraw => {
                self.push(Frame::DrawCard { seat: s });
                self.push(Frame::Tuck { seat: s, target: slot });
            }
            Power::DiscardFoodTuckTwo(food) => {
                self.players[seat].food[food as usize] -= 1;
                self.draw_from_deck();
                self.draw_from_deck();
                self.bird_at_mut(seat, slot).tucked += 2;
            }
            Power::TuckAndLayEggOnThis => {
                if crate::power::has_room(self.bird_at(seat, slot)) {
                    self.bird_at_mut(seat, slot).eggs += 1;
                }
                self.push(Frame::Tuck { seat: s, target: slot });
            }
            Power::TuckAndLayEggOnAnyBird => {
                self.push(lay(NestType::None, Excl::No, false));
                self.push(Frame::Tuck { seat: s, target: slot });
            }
            Power::TuckThenGain(mask) => {
                self.push(Frame::GainSupply { seat: s, mask, left: 1 });
                self.push(Frame::Tuck { seat: s, target: slot });
            }
            Power::HuntForFood(food) => {
                let rolls = 5 - self.feeder.len();
                self.chance_count += 1;
                let mut success = false;
                let mut dice = ArrayVec::<FoodDie, 5>::new();
                for _ in 0..rolls {
                    let die = FoodDie::ALL[self.rng.below(6)];
                    success |= die.meets(1 << food as u8);
                    dice.push(die);
                }
                self.note(crate::log::LogEvent::HuntRolled {
                    player: s,
                    card,
                    food,
                    dice,
                    success,
                });
                if success {
                    self.bird_at_mut(seat, slot).cached += 1;
                    self.push(Frame::Pink {
                        event: Event::Hunt,
                        off: 1,
                        cell: 0,
                    });
                }
            }
            Power::HuntForBird(limit) => {
                let drawn = self.draw_from_deck();
                let success = BIRDS[drawn as usize].wingspan < limit;
                self.note(crate::log::LogEvent::HuntRevealed {
                    player: s,
                    card,
                    revealed: drawn,
                    success,
                });
                if success {
                    self.bird_at_mut(seat, slot).tucked += 1;
                    self.push(Frame::Pink {
                        event: Event::Hunt,
                        off: 1,
                        cell: 0,
                    });
                } else {
                    self.discard.push(drawn);
                }
            }
            Power::GainFoodIfAvailable { restrict, cache } => {
                let dest = if cache { Dest::MaybeCache(slot) } else { Dest::Hand };
                self.push(Frame::Feeder {
                    stage: 0,
                    seat: s,
                    restrict,
                    dest,
                });
            }
            Power::EatEggs(n) => {
                self.push(Frame::GainSupply {
                    seat: s,
                    mask: ANY_FOOD,
                    left: n,
                });
                self.push(Frame::DiscardEgg {
                    seat: s,
                    exclude: Some(slot),
                });
            }
            Power::BirdfeederDraft => self.push(Frame::ChooseFirst { seat: s }),
            Power::CacheFromSupply(_) => self.bird_at_mut(seat, slot).cached += 1,
            Power::GainFromSupply(food) => self.players[seat].food[food as usize] += 1,
            Power::AllPlayersGainFromSupply(food) => {
                for p in self.players.iter_mut() {
                    p.food[food as usize] += 1;
                }
            }
            Power::TradeFood => self.push(Frame::Trade {
                stage: 0,
                seat: s,
                give: Food::Worm,
            }),
            Power::AllPlayersDraw => {
                for p in 0..self.players.len() {
                    let drawn = self.draw_from_deck();
                    self.players[p].hand.insert(drawn);
                }
            }
            Power::DrawOne => self.push(Frame::DrawCard { seat: s }),
            Power::DiscardEggDrawTwo => {
                self.push(Frame::DrawCard { seat: s });
                self.push(Frame::DrawCard { seat: s });
                self.push(Frame::DiscardEgg { seat: s, exclude: None });
            }
            Power::DrawThenDiscardAtEnd(n) => {
                for _ in 0..n {
                    self.push(Frame::DrawCard { seat: s });
                }
                self.players[seat].end_of_turn_discards += 1;
            }
            Power::BenefitForSmallest(habitat) => {
                let n = self.players.len();
                let order: Vec<usize> = (0..n).map(|k| (seat + k) % n).collect();
                let fewest = order
                    .iter()
                    .map(|&p| self.players[p].board.row(habitat).len())
                    .min()
                    .unwrap();
                for &p in order.iter().rev() {
                    if self.players[p].board.row(habitat).len() == fewest {
                        match habitat {
                            Habitat::Forest => self.push(Frame::Feeder {
                                stage: 0,
                                seat: p as u8,
                                restrict: ANY_FOOD,
                                dest: Dest::Hand,
                            }),
                            Habitat::Wetlands => self.push(Frame::DrawCard { seat: p as u8 }),
                            Habitat::Grassland => unreachable!("no such power"),
                        }
                    }
                }
            }
            Power::MoveIfRightmost => self.push(Frame::Move { seat: s, slot }),
            Power::RepeatBrownPower { hunt_only } => self.push(Frame::Repeat {
                seat: s,
                slot,
                hunt_only,
            }),
            Power::GainThreeFromSupply(food) => self.players[seat].food[food as usize] += 3,
            Power::BirdCardDraft => {
                self.draft_pool.clear();
                for _ in 0..=self.players.len() {
                    let drawn = self.draw_from_deck();
                    self.draft_pool.push(drawn);
                }
                self.push(Frame::Draft { start: s, i: 0 });
            }
            Power::LayOnTypedNests(nest) => {
                for bird in self.players[seat].board.rows.iter_mut().flatten() {
                    if crate::power::has_room(bird) && crate::power::nest_matches(bird, nest) {
                        bird.eggs += 1;
                    }
                }
            }
            Power::DrawTwoBonusKeepOne => {
                self.bonus_pool.clear();
                for _ in 0..2 {
                    let drawn = self.draw_bonus();
                    self.bonus_pool.push(drawn);
                }
                self.push(Frame::BonusKeep { seat: s });
            }
            Power::DrawTwo => {
                self.push(Frame::DrawCard { seat: s });
                self.push(Frame::DrawCard { seat: s });
            }
            Power::PlayAdditionalBird => {
                self.push(Frame::PlayBird {
                    stage: 0,
                    card: 0,
                    habitat: slot.habitat,
                    forced: true,
                });
            }
            Power::GainAllFromFeeder(food) => self.push(Frame::TakeAll {
                stage: 0,
                seat: s,
                food,
            }),
            Power::DrawAllFromTray => {
                let tray = std::mem::take(&mut self.tray);
                for c in tray {
                    self.players[seat].hand.insert(c);
                }
            }
            Power::BroodParasite(nest) => self.push(lay(nest, Excl::Slot(slot), false)),
            Power::Scavenge => self.push(feeder(Dest::Hand)),
            Power::OtherPlaysBirdGainFood { food, .. } => self.players[seat].food[food as usize] += 1,
            Power::OtherPlaysBirdTuck(_) => self.push(Frame::Tuck { seat: s, target: slot }),
            Power::OtherGainsFoodCache(_) => self.bird_at_mut(seat, slot).cached += 1,
        }
    }

    // --- Answers -----------------------------------------------------------------------------------------------

    fn resolve(&mut self, seat: usize, prompt: Prompt, choice: Choice) {
        if prompt == Prompt::SetupDiscard {
            self.players[seat].setup_log.push(choice);
        }
        match (prompt, choice) {
            (Prompt::SetupDiscard, Choice::Food(f)) => self.players[seat].food[f as usize] -= 1,
            (Prompt::SetupDiscard, Choice::Bird(c)) => {
                self.players[seat].hand.remove(c);
                self.discard.push(c);
            }
            (Prompt::SetupDiscard, Choice::Bonus(c)) => {
                self.players[seat].bonus.retain(|b| *b != c);
                self.bonus_discard.push(c);
            }
            (Prompt::ChooseAction, Choice::Action(action)) => {
                self.gained_mask = 0;
                let board = &self.players[seat].board;
                let frame = match action {
                    Action::PlayBird => Frame::PlayBird {
                        stage: 0,
                        card: 0,
                        habitat: Habitat::Forest,
                        forced: false,
                    },
                    Action::GainFood => Frame::GainFood {
                        stage: 0,
                        left: (board.row(Habitat::Forest).len() / 2 + 1) as u8,
                    },
                    Action::LayEggs => Frame::LayEggs {
                        stage: 0,
                        left: (board.row(Habitat::Grassland).len() / 2 + 2) as u8,
                    },
                    Action::DrawCards => Frame::DrawCards {
                        stage: 0,
                        left: (board.row(Habitat::Wetlands).len() / 2 + 1) as u8,
                    },
                };
                self.push(frame);
            }
            (Prompt::ChooseBirdToPlay, Choice::Bird(card)) => {
                if let Frame::PlayBird { habitat, forced, .. } = *self.top() {
                    let stage = if forced { 2 } else { 1 };
                    *self.top() = Frame::PlayBird {
                        stage,
                        card,
                        habitat,
                        forced,
                    };
                }
            }
            (Prompt::ChooseHabitat(card), Choice::Habitat(habitat)) => {
                *self.top() = Frame::PlayBird {
                    stage: 2,
                    card,
                    habitat,
                    forced: false,
                };
            }
            (Prompt::PayFood { .. }, Choice::Food(f)) => {
                self.players[seat].food[f as usize] -= 1;
                if let Frame::Pay { left, .. } = self.top() {
                    *left -= 1;
                }
            }
            (Prompt::DiscardEggFrom, Choice::Slot(s)) => {
                self.bird_at_mut(seat, s).eggs -= 1;
                self.pop();
            }
            (Prompt::LayEggOn, Choice::Slot(s)) => {
                self.bird_at_mut(seat, s).eggs += 1;
                if let Frame::LayEgg { record: true, .. } = self.top() {
                    self.first_laid = Some(s);
                }
                self.pop();
            }
            (Prompt::ResetFeeder(_), answer) => {
                if answer == Choice::Yes {
                    self.reset_feeder();
                }
                if let Frame::Feeder { stage, .. } = self.top() {
                    *stage = if answer == Choice::Yes { 0 } else { 2 };
                }
            }
            (Prompt::ResetInsteadOfTakeAll(_), answer) => {
                if answer == Choice::Yes {
                    self.reset_feeder();
                }
                if let Frame::TakeAll { stage, .. } = self.top() {
                    *stage = if answer == Choice::Yes { 0 } else { 2 };
                }
            }
            (Prompt::FeederDie, Choice::Die(die)) => {
                let at = self
                    .feeder
                    .iter()
                    .position(|&d| d == die)
                    .expect("die is in the feeder");
                self.feeder.remove(at);
                if self.feeder.is_empty() {
                    self.reset_feeder();
                }
                let Frame::Feeder {
                    restrict, seat, dest, ..
                } = *self.top()
                else {
                    unreachable!()
                };
                let faces = die.faces() & restrict;
                if faces.count_ones() == 1 {
                    let food = Food::ALL.into_iter().find(|&f| faces >> f as u8 & 1 == 1).unwrap();
                    self.gain_from_die(seat as usize, food, dest);
                } else {
                    *self.top() = Frame::Feeder {
                        stage: 4,
                        seat,
                        restrict,
                        dest,
                    };
                    let options: Options = Food::ALL
                        .into_iter()
                        .filter(|&f| faces >> f as u8 & 1 == 1)
                        .map(Choice::Food)
                        .collect();
                    self.offer(seat as usize, Prompt::DieFace(die), options);
                }
            }
            (Prompt::DieFace(_), Choice::Food(food)) => {
                let Frame::Feeder { seat, dest, .. } = *self.top() else {
                    unreachable!()
                };
                self.gain_from_die(seat as usize, food, dest);
            }
            (Prompt::CacheGained(food), answer) => {
                let Frame::Feeder {
                    dest: Dest::MaybeCache(slot),
                    ..
                } = *self.top()
                else {
                    unreachable!()
                };
                if answer == Choice::Yes {
                    self.bird_at_mut(seat, slot).cached += 1;
                } else {
                    self.players[seat].food[food as usize] += 1;
                }
                self.pop();
            }
            (Prompt::DiscardBirdForFood, answer) => {
                if let Frame::GainFood { left, .. } = *self.top() {
                    *self.top() = Frame::GainFood { stage: 3, left };
                    if answer == Choice::Yes {
                        self.push(Frame::Feeder {
                            stage: 0,
                            seat: seat as u8,
                            restrict: ANY_FOOD,
                            dest: Dest::Action,
                        });
                        self.push(Frame::DiscardBird { seat: seat as u8 });
                    }
                }
            }
            (Prompt::DiscardFoodForEgg, answer) => {
                if let Frame::LayEggs { left, .. } = *self.top() {
                    *self.top() = Frame::LayEggs { stage: 3, left };
                    if answer == Choice::Yes {
                        self.push(Frame::LayEgg {
                            seat: seat as u8,
                            nest: NestType::None,
                            exclude: Excl::No,
                            record: false,
                        });
                        self.push(Frame::DiscardFood { seat: seat as u8 });
                    }
                }
            }
            (Prompt::DiscardEggForCard, answer) => {
                if let Frame::DrawCards { left, .. } = *self.top() {
                    *self.top() = Frame::DrawCards { stage: 3, left };
                    if answer == Choice::Yes {
                        self.push(Frame::DrawCard { seat: seat as u8 });
                        self.push(Frame::DiscardEgg {
                            seat: seat as u8,
                            exclude: None,
                        });
                    }
                }
            }
            (Prompt::DiscardBird, Choice::Bird(c)) => {
                self.players[seat].hand.remove(c);
                self.discard.push(c);
                self.pop();
            }
            (Prompt::DiscardFood, Choice::Food(f)) => {
                self.players[seat].food[f as usize] -= 1;
                self.pop();
            }
            (Prompt::CardSource, Choice::Bird(c)) => {
                let at = self.tray.iter().position(|&t| t == c).expect("card is in the tray");
                self.tray.remove(at);
                self.players[seat].hand.insert(c);
                self.pop();
            }
            (Prompt::CardSource, Choice::Deck) => {
                let card = self.draw_from_deck();
                self.players[seat].hand.insert(card);
                self.pop();
            }
            (Prompt::TuckBird, Choice::Bird(c)) => {
                let Frame::Tuck { target, .. } = *self.top() else {
                    unreachable!()
                };
                self.players[seat].hand.remove(c);
                self.bird_at_mut(seat, target).tucked += 1;
                self.pop();
            }
            (Prompt::GainFromSupply, Choice::Food(f)) => {
                self.players[seat].food[f as usize] += 1;
                if let Frame::GainSupply { left, .. } = self.top() {
                    *left -= 1;
                }
            }
            (Prompt::TradeAway, Choice::Food(f)) => {
                self.players[seat].food[f as usize] -= 1;
                *self.top() = Frame::Trade {
                    stage: 1,
                    seat: seat as u8,
                    give: f,
                };
            }
            (Prompt::TradeFor, Choice::Food(f)) => {
                self.players[seat].food[f as usize] += 1;
                self.pop();
            }
            (Prompt::ChooseFirstEater, Choice::Player(first)) => {
                self.pop();
                let n = self.players.len();
                for k in (0..n).rev() {
                    let eater = (first as usize + k) % n;
                    self.push(Frame::Feeder {
                        stage: 0,
                        seat: eater as u8,
                        restrict: ANY_FOOD,
                        dest: Dest::Hand,
                    });
                }
            }
            (Prompt::MoveTo(_), Choice::Habitat(to)) => {
                let Frame::Move { slot, .. } = *self.top() else {
                    unreachable!()
                };
                let bird = self.players[seat].board.rows[slot.habitat as usize]
                    .pop()
                    .expect("bird to move");
                self.players[seat].board.rows[to as usize].push(bird);
                self.pop();
            }
            (Prompt::RepeatPower, Choice::Slot(target)) => {
                self.pop();
                self.push(Frame::Power {
                    seat: seat as u8,
                    slot: target,
                });
            }
            (Prompt::DraftPick, Choice::Bird(c)) => {
                let at = self
                    .draft_pool
                    .iter()
                    .position(|&t| t == c)
                    .expect("card is in the pool");
                self.draft_pool.remove(at);
                self.players[seat].hand.insert(c);
                if let Frame::Draft { i, .. } = self.top() {
                    *i += 1;
                }
            }
            (Prompt::KeepBonus, Choice::Bonus(c)) => {
                self.players[seat].bonus.push(c);
                let pool = std::mem::take(&mut self.bonus_pool);
                self.bonus_discard.extend(pool.into_iter().filter(|&b| b != c));
                self.pop();
            }
            (Prompt::Activate(_), answer) => self.resolve_activation(seat, answer == Choice::Yes),
            (prompt, choice) => unreachable!("{choice:?} is not an answer to {prompt:?}"),
        }
    }

    /// Food has been taken from a die: put it where the feeder frame says.
    fn gain_from_die(&mut self, seat: usize, food: Food, dest: Dest) {
        match dest {
            Dest::Action => {
                self.players[seat].food[food as usize] += 1;
                self.gained_mask |= 1 << food as u8;
                self.pop();
            }
            Dest::Hand => {
                self.players[seat].food[food as usize] += 1;
                self.pop();
            }
            Dest::MaybeCache(_) => {
                if let Frame::Feeder { stage, .. } = self.top() {
                    *stage = 5;
                }
                self.offer(seat, Prompt::CacheGained(food), Self::yes_no());
            }
        }
    }

    /// The answer to "Activate this bird's power?", for whichever frame asked.
    fn resolve_activation(&mut self, seat: usize, yes: bool) {
        let s = seat as u8;
        match *self.top() {
            Frame::BrownRow { habitat, next, .. } => {
                if yes {
                    self.push(Frame::Power {
                        seat: s,
                        slot: Slot {
                            habitat,
                            index: (next + 1) as u8,
                        },
                    });
                }
            }
            Frame::Pink { cell, .. } => {
                if yes {
                    let c = cell as usize - 1;
                    let slot = Slot {
                        habitat: Habitat::ALL[c / 5],
                        index: (c % 5) as u8,
                    };
                    self.bird_at_mut(seat, slot).pink_ready = false;
                    self.push(Frame::Power { seat: s, slot });
                }
            }
            Frame::PlayBird { habitat, .. } => {
                if yes {
                    let index = self.players[seat].board.row(habitat).len() as u8 - 1;
                    self.push(Frame::Power {
                        seat: s,
                        slot: Slot { habitat, index },
                    });
                }
            }
            other => unreachable!("activation answered with {other:?} on top"),
        }
    }
}
