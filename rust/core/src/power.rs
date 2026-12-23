//! When a bird power can be activated. Players are never offered a power that can do nothing.

use crate::cards::BIRDS;
use crate::decision::Slot;
use crate::state::Game;
use crate::types::{BirdSlot, Color, Habitat, NestType, Power};

/// Whether an egg can still be laid on this bird.
pub fn has_room(slot: &BirdSlot) -> bool {
    slot.eggs < BIRDS[slot.card as usize].nest_size
}

pub fn nest_matches(slot: &BirdSlot, nest: NestType) -> bool {
    nest == NestType::None || BIRDS[slot.card as usize].nest.counts_as(nest)
}

pub fn slot_of(game: &Game, seat: usize, slot: Slot) -> &BirdSlot {
    &game.players[seat].board.rows[slot.habitat as usize][slot.index as usize]
}

impl Game {
    /// Whether the feeder could give food matching the restriction (a feeder showing one face can be rerolled).
    pub fn feeder_can_gain(&self, restrict: u8) -> bool {
        restrict == crate::decision::ANY_FOOD
            || self.feeder.iter().all(|&d| d == self.feeder[0])
            || self.feeder.iter().any(|d| d.meets(restrict))
    }

    /// Slots in `habitat`'s row that a repeat power could repeat.
    pub fn repeatable(&self, seat: usize, habitat: Habitat, hunt_only: bool) -> Vec<Slot> {
        let row = self.players[seat].board.row(habitat);
        (0..row.len())
            .map(|i| Slot {
                habitat,
                index: i as u8,
            })
            .filter(|&s| {
                let power = BIRDS[row[s.index as usize].card as usize].power;
                power.color() == Color::Brown
                    && if hunt_only {
                        power.is_hunt()
                    } else {
                        !matches!(power, Power::RepeatBrownPower { .. })
                    }
                    && self.can_activate(seat, s)
            })
            .collect()
    }

    /// Habitats a rightmost bird could move to.
    pub fn move_targets(&self, seat: usize, slot: Slot) -> Vec<Habitat> {
        let board = &self.players[seat].board;
        if slot.index as usize + 1 != board.row(slot.habitat).len() {
            return vec![];
        }
        Habitat::ALL
            .into_iter()
            .filter(|&h| h != slot.habitat && board.row(h).len() < 5)
            .collect()
    }

    /// Birds in hand that the "play an additional bird" power could play in `habitat`.
    pub fn additional_birds(&self, seat: usize, habitat: Habitat) -> Vec<u8> {
        let player = &self.players[seat];
        if !player.board.can_play(habitat) {
            return vec![];
        }
        player
            .hand
            .iter()
            .filter(|&c| BIRDS[c as usize].habitats.contains(&habitat) && player.can_pay(c))
            .collect()
    }

    pub fn can_activate(&self, seat: usize, slot: Slot) -> bool {
        let player = &self.players[seat];
        let this = slot_of(self, seat, slot);
        let power = BIRDS[this.card as usize].power;
        let any_room = |nest: NestType, except: Option<Slot>| {
            Habitat::ALL.into_iter().any(|h| {
                player.board.row(h).iter().enumerate().any(|(i, b)| {
                    has_room(b)
                        && nest_matches(b, nest)
                        && except
                            != Some(Slot {
                                habitat: h,
                                index: i as u8,
                            })
                })
            })
        };
        match power {
            Power::None => false,
            Power::LayEggOnAnyBird => any_room(NestType::None, None),
            Power::LayEggOnThisBird => has_room(this),
            Power::AllPlayersLayOnNest(nest) => self
                .players
                .iter()
                .any(|p| p.board.birds().any(|b| has_room(b) && nest_matches(b, nest))),
            Power::TuckAndDraw
            | Power::TuckAndLayEggOnThis
            | Power::TuckAndLayEggOnAnyBird
            | Power::TuckThenGain(_) => !player.hand.is_empty(),
            Power::OtherPlaysBirdTuck(_) => !player.hand.is_empty(),
            Power::DiscardFoodTuckTwo(food) => player.food[food as usize] > 0,
            Power::HuntForFood(_) => self.feeder.len() < 5,
            Power::HuntForBird(_) => true,
            Power::GainFoodIfAvailable { restrict, .. } => self.feeder_can_gain(restrict),
            Power::EatEggs(_) => Habitat::ALL.into_iter().any(|h| {
                player.board.row(h).iter().enumerate().any(|(i, b)| {
                    b.eggs > 0
                        && slot
                            != Slot {
                                habitat: h,
                                index: i as u8,
                            }
                })
            }),
            Power::TradeFood => player.total_food() > 0,
            Power::DiscardEggDrawTwo => player.board.eggs() > 0,
            Power::MoveIfRightmost => !self.move_targets(seat, slot).is_empty(),
            Power::RepeatBrownPower { hunt_only } => !self.repeatable(seat, slot.habitat, hunt_only).is_empty(),
            Power::LayOnTypedNests(nest) => any_room(nest, None),
            Power::PlayAdditionalBird => !self.additional_birds(seat, slot.habitat).is_empty(),
            Power::GainAllFromFeeder(food) => self.feeder_can_gain(1 << food as u8),
            Power::DrawAllFromTray => !self.tray.is_empty(),
            Power::BroodParasite(nest) => any_room(nest, Some(slot)),
            Power::BirdfeederDraft
            | Power::CacheFromSupply(_)
            | Power::GainFromSupply(_)
            | Power::AllPlayersGainFromSupply(_)
            | Power::AllPlayersDraw
            | Power::DrawOne
            | Power::DrawThenDiscardAtEnd(_)
            | Power::BenefitForSmallest(_)
            | Power::GainThreeFromSupply(_)
            | Power::BirdCardDraft
            | Power::DrawTwoBonusKeepOne
            | Power::DrawTwo
            | Power::Scavenge
            | Power::OtherPlaysBirdGainFood { .. }
            | Power::OtherGainsFoodCache(_) => true,
        }
    }
}
