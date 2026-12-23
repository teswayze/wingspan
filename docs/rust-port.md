# Porting the engine and bots to Rust

Status: proposal, decisions in section 9 settled. **Active scope: milestones 1–3 (engine with all powers), Rust only.** Author: Claude, for Thomas. Scope: core set only, 2–5 players
(dynamic, arrays sized for 5), both goal boards, Rust workspace in this repo under `rust/`.

**Source of truth:** the official rulebook and appendix, not the Python engine. Python is read as a guide while porting
(and for a one-time export of card data); there is no runtime or test-time interaction with it. The end state is a
Rust-only repository: engine, bots, terminal UI, matchup/SPRT and model fitting. Python is frozen after milestone 3 and
then deleted.

## 1. Why, and what "done" means

The value model has gone as far as a quasi-linear model of the position can. The next gains (the Painted Whitestart
food loop, turn-budget effects, per-bird interactions) need richer models, and those need orders of magnitude more
games than 100k games at ~1 ms of engine time each (the sandbox has 2 cores; a 100k-game fit is ~10 minutes, and a
policy-iteration loop needs many of those).

Two costs dominate today:

* **Engine speed.** ~1 ms per random playout, ~5–8 ms per `ValueBot` game.
* **Fork overhead.** ~70% of a 1.65 ms Monte Carlo rollout is `fork`/copy-on-write/exit, not game logic. It exists only
  because the Python engine blocks inside `Player.decide()` deep in the call stack, so the only way to "go back and try
  another option" is to copy the whole process.

The point of the port is not just a faster engine. It is an engine whose state is a **plain value that can be cloned**,
which removes the fork, makes determinization a method, and makes search over states (ISMCTS and friends) possible.

Targets (measured with `criterion`, on this sandbox):

| | Python today | Rust target |
|---|---|---|
| clone of a full game state | n/a (fork: ~1 ms) | ≤ 300 ns |
| random-vs-random game | ~1 ms | ≤ 30 µs |
| `ValueBot` playout | ~5–8 ms | ≤ 150 µs |
| Monte Carlo decision, 100 rollouts/option, 4 options | ~1 s | ≤ 20 ms |

Done = the Rust engine follows the official rules (rule-derived tests, section 6), the Rust `ValueBot`/Monte Carlo bot reproduce the Python bots' recorded results (statistically),

and a 1M-game data dump + refit takes minutes.

## 2. Architecture: a state machine, not a call stack

The Python engine is written in direct style: `take_turn` calls `play_a_bird_action`, which calls
`player.decide_if_multiple(...)`, which returns a value. Rust has no clonable stackful coroutines, so the control flow
that today lives on the call stack becomes data.

```rust
struct Game { /* all state below, Clone, no heap if we can help it */ }

enum Step {
    Decision(Decision),   // someone must choose; call `apply`
    Over,                 // the game has ended
}

impl Game {
    fn step(&mut self) -> Step;            // run forced moves until a real decision, or the end
    fn apply(&mut self, choice: u8);       // answer the pending decision (an index into its options)
}
```

`step` never asks anyone anything: it advances the machine until it reaches a decision with at least two options, the
decision is stored in the game (so a cloned game carries its own pending question), and `apply` consumes it. A
playout is `loop { match g.step() { Decision(d) => g.apply(policy(&g, &d)), Over => break } }`.

### 2.1 The frame stack

What `take_turn` and friends do implicitly becomes an explicit stack of continuation frames, stored in the game:

```rust
enum Frame {
    Round,                                   // runs turns until the round's actions are used up, then scoring
    Turn { player: u8 },                     // choose an action, run it, end-of-turn discards, refill tray
    GainFood { player: u8, stage: .. },      // n birds in the forest, optional trade-in, then the brown row
    BrownRow { player: u8, habitat: Habitat, next: i8 },   // right to left, "Activate X ability?"
    PlayBird { player: u8, bird: Card, habitat: Habitat, stage: .. },  // pay eggs, pay food, place, pink triggers, white
    Ability { player: u8, bird: BirdRef, step: u8 },       // one power part-way through
    PinkTrigger { event: Event, next: u8 },                // walking the registered pink birds, asking each owner
    Pay { player: u8, cost: Cost, stage: .. },             // choosing which food types to pay with
    Feeder { player: u8, purpose: .. },                    // reset? which die? which face?
    EndOfTurn { player: u8 },
    ..
}
```

`step` pops the top frame, advances it, and may push more (a brown row pushes one `Ability` frame per activated power;
playing a bird pushes pink triggers and the white power). A frame that needs an answer stores the pending `Decision`
and returns. Frames are small `Copy`-ish enums in a fixed-capacity stack (`ArrayVec`, depth ≤ 16 in practice), so
cloning the game stays a `memcpy`.

Decisions can belong to a player who is **not** the one whose turn it is (pink powers fire during other turns), so
`Decision` carries the player. (Python does the same: `Trigger.__call__` asks the owner.)

### 2.2 Decisions are typed, not strings

Python identifies decisions by prompt strings (and `ValueBot` string-matches them). In Rust:

```rust
struct Decision { player: u8, prompt: Prompt, options: Options }

enum Prompt {
    ChooseAction, ChooseBirdToPlay, ChooseHabitat(Card), Activate(BirdRef), Trade(TradeKind),
    SetupDiscard, DiscardBird, TuckBird, KeepBird, DiscardFood, DiscardEgg, ChooseBirdToLayOn,
    FeederReset, FeederDie, FeederFace, PayFood { left: u8 }, TrayOrDeck, GainFoodFromSupply,
    ..   // one variant per distinct prompt in the Python engine (~40 today)
}

enum Options {            // already in canonical order
    Actions(ArrayVec<Action, 4>), Birds(ArrayVec<Card, 8>), Foods(FoodMask), Habitats(..), YesNo, Players(..), Dice(..),
}
```

A response is `u8`, an index into the canonical option list. That is also the scripting format used by the tests, so a
game is fully described by `(seed or chance script, [u8])`.

Two conventions that tests and bots rely on:

* A decision with exactly one option is resolved silently, except where the rules give a player a real choice that the
  UI should show. Python is inconsistent here (e.g. "Choose which player goes first" is asked even with one option);
  the port sets this per prompt in a table rather than inheriting accidents.
* Option order is canonical (sorted by card id / enum value), so a choice index means the same thing every run.

### 2.3 Pink power triggers

Python keeps four `Trigger` registries (`on_lay_eggs_action`, `on_successful_hunt`, `on_bird_played_in[habitat]`,
`on_food_gained_from_action[food]`), each a flat list of `(BirdState, PlayerState)` in registration order. **That order
is wrong** (a Python bug, relevant for e.g. the vultures that compete for the same cached food/cards).

The rule: when an event fires, eligible pink powers resolve in **turn order, starting with the player after the one who
triggered it**, and the triggering player last. Within one player, birds go in row order (habitat, then left to
right; confirm against the rulebook, and the wording for several pinks of one player). The port does not keep
registries at all. On an event the engine pushes a `PinkTrigger { event, seat_offset, bird_index }` frame that walks
seats from `trigger_player + 1` around the table and, per seat, that player's board for birds whose power
matches the event and whose `pink_ready` flag is set. This also removes a whole class of stale-registration bugs
(a power is a property of a bird on a board, not an entry in a list). The `pink_ready` flag is per bird
(once between that player's turns).

## 3. State layout

Everything is small integers and fixed-size arrays; nothing allocates during a game.

```rust
type Card = u8;                       // index into the card table (core set: ~170 birds)
struct BirdSlot { card: Card, eggs: u8, cached: u8, tucked: u8, pink_ready: bool }

struct Player {
    food: [u8; 5],                    // counts by type
    hand: BitSet192,                  // bird cards in hand (order is irrelevant)
    bonus: ArrayVec<BonusId, 8>,
    rows: [ArrayVec<BirdSlot, 5>; 3],
    actions_left: u8, end_of_turn_discards: u8,
    round_scores: [u8; 4],
}

struct Game {
    players: ArrayVec<Player, 5>, turn_order: ..,
    deck: ArrayVec<Card, 192>,        // ORDER MATTERS: the hidden top of the deck
    tray: ArrayVec<Card, 3>, discard: BitSet192-or-vec,
    feeder: [FoodDie; 5], feeder_len: u8,
    bonus_deck: ..., goals: [GoalId; 4], round: u8,
    triggers: Triggers, frames: ArrayVec<Frame, 16>, pending: Option<Decision>,
    rng: Xoshiro256,                  // see 3.1
}
```

Hands are bitsets (a hand is a set, and the bird-value regression wants membership anyway). The deck is an ordered
array because draws pop from it. Roughly 1 KB per game, so a clone is a `memcpy`.

### 3.1 Randomness

All chance goes through one interface:

```rust
trait Chance { fn shuffle(&mut self, xs: &mut [Card]); fn die(&mut self) -> FoodDie; .. }
```

Production uses a seeded xoshiro256 inside the game state (cloned with it, so a clone replays the same future unless we
re-determinize). Tests use `Scripted`, which feeds in chosen outcomes (a specific deal, a specific die roll) so rule tests can set up
exact situations. In Rust **a seed plus the choice list does reproduce a game** (it does not in Python, because of
`set` ordering).

### 3.2 Hidden information and honest bots

Hidden to a player: the order of the bird deck and bonus deck, every opponent's hand and bonus cards. Everything else is
public.

* `Game::view(player) -> View` exposes only what that player may see (opponents as sizes, boards in full), and bots
  take `&View` plus the `Decision`. A rollout policy for a *simulated* seat may be given the same view of that seat.
* `Game::determinize(&mut self, me: u8)` uniformly re-deals everything hidden from `me` (the unseen cards are the
  deck plus opponents' hands, minus what is known). It is a few shuffles on a clone, replacing the fork-and-shuffle of
  `fork_monte_carlo.determinize`.

## 4. Cards and powers

### 4.1 Card data is generated, not retyped

`birds.py` is ~1800 lines of data and `bonus_cards.py`/`goal_tiles.py` ~430 more. A one-off script,
`tools/export_cards.py`, imports the Python tables and writes `cards.rs`, which is then checked in and owned by Rust (no
drift check; the script is deleted with Python). Bird data is spot-checked against the physical card list in milestone 1. Exported per bird: points, habitats, food cost (sum/union, wilds), nest type and size, wingspan,
name, and the power as `(AbilityKind, params)`.

Bonus cards are Python predicates over birds (name-word matching, nest types, costs, wingspans...). Rather than port
the predicates, the exporter **evaluates each predicate on every bird** and stores a bitmask of qualifying birds plus the
scoring tiers (or per-bird points); the masks are then reviewed against the official appendix lists, which are the
authority. Scoring a bonus card is then `popcount(mask & board_birds)` into a tier table. End
of round goals are ~12 small classes and are ported by hand (they inspect eggs, nests, sets).

### 4.2 Powers

There are about 40 power classes in `expansions/core/abilities.py`. The port represents a power as data,
`enum Ability { GainFromSupply{food}, LayEggOnAnyBird, HuntForBird{limit}, .. }`, with:

* `can_activate(&Game, BirdRef) -> bool` (players are never offered a power that can do nothing; this rule is
  already in the Python engine and is what `ability_value.py` mirrors);
* `begin(&mut Game, BirdRef)`, which pushes the frames for the power.

Most powers are a short sequence from a shared vocabulary: `GainFood(source)`, `LayEgg(target)`, `Tuck`, `Draw(n,
source)`, `Hunt(kind)`, `Cache`, `Discard(kind)`, with a precondition. Those are written once as steps and shared
by every power that uses them. The exotic ones (`RepeatBrownPower`, `PlayAdditionalBird`, `BirdCardDraft`,
`BirdfeederDraft`, `MoveIfRightmost`) get hand-written frames.

The second benefit: the effects table behind `ability_value.py` (what a power is worth in resource terms) can be derived
from the same step lists instead of being a parallel hand-maintained `isinstance` chain.

## 5. Bots, search and data

```rust
trait Bot { fn decide(&mut self, view: &View, d: &Decision) -> u8; }
```

* `RandomBot`, `ValueBot` (features, `coefficients.json`, `bird_values.json`, abilities, the order-only bird rules, all
  ported from the Python module by module), and `MonteCarloBot { rollouts_per_option, rollout_bot }`.
* **Monte Carlo** is `for option: for _ in 0..n { let mut g = game.clone(); g.determinize(me); g.apply(option); play to the
  end with the rollout bot; record margin }`. No processes, no pipes, no timeouts. Rayon parallelism across rollouts if
  the sandbox ever has more cores.
* Later, with states as values: ISMCTS / UCT with the value bot as the default policy, adaptive allocation of rollouts
  across options, truncated rollouts evaluated by the value model.

### 5.1 Matchups

`wingspan-cli matchup A B --sprt` reproduces `bots/matchup.py`: seed-paired games in both seat orders, the same GSPRT on
pair scores, same flags (`--p0 --p1 --alpha --beta`), the same player argument names (`value`, `value-no-birds`,
`monte-carlo-N`, ...). Because games are cheap, multi-process fan-out is a plain thread pool with one game per task.

### 5.2 Data for fitting

Fitting is in Rust (section 7). The `dump` command writes snapshot rows (round, resources, gain, held birds) plus
richer fields (actions remaining, both boards, the action taken and the position after it, for on-policy Q(s, a)) as raw
little-endian arrays with a JSON header, so any external tool could read them later. The model files
(`coefficients.json`, `bird_values.json`) are read by the Rust `ValueBot`. `Resources` and `Features` are checked
against numbers recorded from the Python implementation on a handful of exported positions before it is deleted.

## 6. Testing: the rulebook decides

There is no oracle and no Python harness. The Python engine has known bugs (pink order, the Anatomist `TUFT` entry),
and a replay harness would keep the Python stack alive. Instead:

1. **Rule-derived unit tests.** Each action, ability and scoring rule gets cases written from the official rulebook and
   appendix (card text as printed), citing the rule. Python's `test/test_abilities*.py` are read as a list of
   scenarios worth covering, and each expected result is re-checked against the rule text before being copied.
2. **Per-bird coverage.** A generated test per bird puts it on a board in a scenario for its power type (activate,
   decline, cannot-activate) and checks resource conservation and the "never offered a power that can do nothing" rule,
   so every one of the ~170 birds is exercised.
3. **Invariants** (`proptest`) over random play: all cards accounted for (deck + discard + tray + hands + boards +
   tucked = total), no negative counts, action budgets, scores equal the sum of their parts, `step` always makes
   progress. Millions of random games double as fuzzing for the frame stack.
4. **Statistical sanity** against numbers already recorded from the Python engine (random and value bots: score mean/sd,
   birds played per game, seat win split). Differences are settled by reading the rule, not by assuming Python is right.
5. **Determinism and clone tests:** a cloned game given the same choices and chance reaches the same state; scripted
   chance replays a game exactly.

Discrepancies found between Python's behaviour and the rules go in `docs/rules-discrepancies.md` with the rule text and
the guarding test.

## 7. Repository layout and tooling

```
rust/
  Cargo.toml                 # workspace
  core/       cards.rs (one-off export, then hand-owned), state.rs, engine/*.rs (frames, powers), chance.rs, view.rs, score.rs
  bots/       random.rs, value.rs (+ features), mc.rs        # milestones 4-5
  cli/        play (terminal UI), matchup, dump               # play is part of milestone 3; the rest later
tools/export_cards.py        # one-off, deleted with Python
```

Dependencies are kept small: `serde`/`serde_json` for the model files, `clap` for the CLI, `arrayvec`, `criterion` and
`proptest` for dev, and a hand-rolled xoshiro256 (no `rand`, so chance is fully ours). The toolchain is installed in the
sandbox (`cargo 1.97`) and crates.io is reachable from it, so everything can be built and benchmarked here.

The terminal UI is a Rust crate on the same `Decision`/`View` types the bots use (a human is just another `Bot`).
Model fitting moves to Rust too: the current fits (OLS on a few dozen features; the joint bird regression with a
~200×200 Gram matrix) are normal equations plus a Cholesky solve. Richer model families are deferred; the `dump`
command writes raw arrays with a JSON header so any external tool can read them if we choose to fit there later.

## 8. Milestones (each ends with something runnable and a test that would catch a regression)

1. **Skeleton + data.** Workspace, one-off `export_cards.py` and `cards.rs`, `Game` setup from a `Scripted` chance source,
   scoring (birds, eggs, cache, tuck, bonus cards, goals). Acceptance: rule-derived scoring tests (each bonus card and
   goal tile against appendix examples) pass; card tables spot-checked; setup invariants hold for 100k random deals.
2. **Actions without powers.** `step`/`apply`, the four actions, bird payment, feeder, tray/deck draws, end of turn,
   rounds and goals; every power treated as "does nothing". Acceptance: rule-derived tests for each action and payment
   case; random-play invariants over 1M games; clone/determinism tests.
3. **Powers + terminal play.** Step vocabulary first (the ~25 simple powers), then the exotic ones, then pink triggers in
   rulebook order, then a `play` terminal UI so a human can play a full game against random bots. Acceptance: per-bird
   coverage tests for every bird, rule tests for each exotic power and for trigger order, invariants over 1M games, and
   statistical sanity against recorded Python numbers.
4. **Bots + matchup.** `RandomBot`, clone-based Monte Carlo with random rollouts, `matchup --sprt`. Acceptance: statistical
   sanity tests (4) pass; the benchmark table in section 1 is met for random playouts and clone.
5. **`ValueBot`.** Features, model files, abilities, bird rules. Acceptance: features and values match numbers recorded
   from Python on exported positions, and the Rust SPRT of `value` vs `value-no-birds` reproduces Python's result.
6. **Data and refit.** `dump`, richer snapshots, policy-iteration loop (play, fit in Rust, write JSON, repeat), per-turn
   refit. This is where the Whitestart question gets answered with data instead of a theory.

Milestones 1–3 are the current scope and the bulk of the work. 4–6 are mostly re-expressing existing Python bots and
fitting in Rust, and are planned in detail once the engine exists. Bot parity tests for milestone 5 will compare against
numbers recorded from the Python bots before it is deleted.

## 9. Decisions (settled)

* Layout: `rust/` workspace in this repo.
* Source of truth is the official rulebook. Python is a guide only; no Python interaction in the build, tests, or
  runtime, and Python is deleted after milestone 3.
* 2–5 players from the start; both goal boards.
* Terminal UI, matchup and fitting are all Rust. No `serve`, no PyO3.
* Current scope: milestones 1–3.
* Known Python discrepancies (tracked in `docs/rules-discrepancies.md`, not to be ported):
  1. Pink trigger order: turn order starting after the triggering player.
  2. Anatomist counted TUFT (Tufted Titmouse); not in the official appendix.
  3. To audit against the rulebook while porting: row order for several pinks of one player, hunting/predator wording,
     birdfeeder reroll rules, end-of-round goal tie-breaking, bonus card appendix lists in general.

## 10. Known hazards

* **Subtle ordering.** Brown powers run right to left; pink triggers fire in turn order from the player after the
  trigger, once between turns;
  a power can be offered then fail (`GainFoodIfAvailable` with a restriction); the feeder can be rerolled when all dice
  agree, recursively, with a prompt each time. Each gets a rule-derived test; none can be assumed.
* **Food payment** has wild costs, union costs and "two of anything for one you lack"; the choice of *which* food to pay is a
  decision (and `num_food_paid` is used by the value model), so `Pay` is a first-class frame.
* **End-of-turn discards** (`DrawThenDiscardAtEnd`) happen after the action's frames have all been popped.
* **Python-only behaviour** not in the rules is not reproduced; it goes in `docs/rules-discrepancies.md`.

## Progress

* Milestone 1 (cards, board, scoring) and 2 (state machine, four actions) are done.
* Milestone 3: all 38 power types, brown rows, pink triggers in turn order, and a terminal `play` UI
  (`cargo run --release -p wingspan-cli -- [players] [seed]`: you are player 0, the others pick at random).
  Remaining before calling it done: audit each power's text and `can_activate` rule against the rulebook (see
  `docs/rules-discrepancies.md`), and record the Python baseline numbers for the statistical checks.
