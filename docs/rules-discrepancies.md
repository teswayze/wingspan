# Rules discrepancies

Where the Python engine (or its data) disagreed with, or may disagree with, the official rules. Each entry: what the
rules say, what Python did, which was wrong, and the test that guards the fix.

## Found

1. **Pink power order.** Rules: eligible pink powers resolve in turn order starting with the player after the one who
   triggered them, the triggering player last. Python: flat registration order. Python wrong. Rust: implemented
   (`pink_order_starts_left_of_the_trigger_and_skips_the_triggering_player` in `rust/core/tests/powers.rs`).
2. **Anatomist and "tuft".** Rules appendix lists no "tuft", so Tufted Titmouse is not an Anatomist bird. Python
   counted it (matching wingsearch); fixed in Python (44 matching birds). Rust bonus masks come from the fixed list.

## To audit against the rulebook

* Blue goal board scoring: Python scores one point per item, capped at 5 (`goal_points`, Blue). Verify the rule and cap.
* Row order for several pink birds of one player that react to the same event.
* Hunting / predator wording; birdfeeder reroll rules; "all dice show X" with fewer dice left.
* Bonus card appendix lists in general (masks exported from Python's predicates; compare each with the appendix).
* Green board placement points with 2 players, and ties (Rust and Python currently agree: places `round + 3`, `round`).

## Choices made in the Rust engine (milestone 2) that differ from Python

* "Discard a food to lay an extra egg" is only offered when some bird has room for an egg (Python offers it regardless).
* Food costs: Python lets any two foods stand in for one missing food of a `Sum` cost (and for a `Union` cost). Carried over
  unchanged; **verify against the rulebook** (it may be an expansion or house rule).
* Setup discards are sequential single-item decisions (as in Python) rather than one "choose what to keep" decision.
* Resetting the birdfeeder is offered whenever all remaining dice agree, including when only one die is left.

## Powers (milestone 3)

* Pink powers are resolved after the triggering action's base effect and **before** the active player's brown row
  (as in Python). Verify against the rulebook whether pink powers wait until the whole action, brown powers included, is done.
* Each power's activation condition (`Game::can_activate`) is ported from Python's `can_activate`; each should be checked
  against the card text, in particular: hunting for food needs a die outside the feeder, and "all players lay" needs a
  qualifying bird with room on any player's board.
* A bird in hand cannot be tucked by a pink power when the hand is empty (not offered), as in Python.
