//! Monte Carlo tree search over stratified worlds.
//!
//! Each world is a complete game (deck order, opponents' hands and future dice are all fixed), so inside a world
//! every player sees everything and the game is deterministic. One tree is grown per world with plain UCT
//! (no priors, no rollouts): a leaf is valued by the current score, each seat's score minus the best other
//! seat's. Opponents maximise their own value (max-n).
//!
//! The root options are not single decisions but *clumps*: complete sequences of the searching player's own
//! decisions up to the first thing the real game has not settled (a deck draw, a dice roll, or another player's
//! decision). Their values are averaged over the worlds.

use std::collections::{HashSet, VecDeque};
use std::hash::{Hash, Hasher};

use wingspan_core::rng::Rng;
use wingspan_core::state::Game;

use crate::Bot;
use crate::world::make_worlds;

const MAX_SEATS: usize = 5;

/// How far a leaf is played out with uniformly random decisions before it is scored.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Rollout {
    /// Score the leaf as it stands.
    None,
    /// Finish the turn in progress.
    Turn,
    /// Finish the round in progress.
    Round,
    /// Play to the end of the game.
    Game,
}

/// Play `game` forward with random decisions as far as `mode` says.
fn roll_out(game: &mut Game, mode: Rollout, rng: &mut Rng) {
    let (round, turn) = (game.round, game.turn);
    while let Some(d) = game.pending() {
        let done = match mode {
            Rollout::None => true,
            Rollout::Turn => (game.round, game.turn) != (round, turn),
            Rollout::Round => game.round != round,
            Rollout::Game => false,
        };
        if done {
            return;
        }
        let n = d.options.len();
        game.apply(rng.below(n));
    }
}

#[derive(Clone, Debug)]
pub struct Config {
    /// How leaves are played out before scoring.
    pub rollout: Rollout,
    /// At least this many worlds (rounded up to a whole number of blocks of the unseen-card pool size).
    pub min_worlds: usize,
    /// Tree iterations per world (at least one per root option).
    pub iterations: usize,
    /// UCB exploration constant, in points.
    pub exploration: f64,
    /// The most root options to compare. A position with more clumps than this (a big board with many powers
    /// to chain) is cut down to a sample spread evenly over the different kinds of first decision (see
    /// `sample_clumps`), the same sample in every world, so the cost of a search stays
    /// about what it is for an ordinary position.
    pub max_clumps: usize,
}

impl Default for Config {
    fn default() -> Config {
        Config {
            rollout: Rollout::None,
            min_worlds: 100,
            iterations: 200,
            exploration: 10.0,
            max_clumps: 1000,
        }
    }
}

#[derive(Clone, Debug)]
pub struct RootOption {
    /// Indices to answer the searching player's consecutive decisions with.
    pub sequence: Vec<usize>,
    /// Mean value over the worlds (points ahead of the best other player), from the searching player's side.
    pub value: f64,
}

#[derive(Clone, Debug)]
pub struct SearchResult {
    pub options: Vec<RootOption>,
    pub best: usize,
    pub worlds: usize,
    /// How many clumps the position has; more than `options.len()` when a sample was taken.
    pub clumps_found: usize,
}

/// Every distinct way for `me` to play out the decisions before the game next needs chance or another player.
pub fn clumps(game: &Game, me: usize) -> Vec<Vec<usize>> {
    fn walk(game: &Game, me: usize, prefix: &mut Vec<usize>, out: &mut Vec<Vec<usize>>, seen: &mut HashSet<u64>) {
        let options = game.pending().expect("a decision is pending").options.len();
        for i in 0..options {
            let mut next = game.clone();
            next.apply(i);
            prefix.push(i);
            let chance = next.chance_count != game.chance_count;
            let mine = next.pending().is_some_and(|d| d.player as usize == me);
            if !chance && mine {
                if seen.insert(next.fingerprint()) {
                    walk(&next, me, prefix, out, seen);
                }
            } else {
                // A leaf. If chance was involved the resulting position differs from world to world, so what
                // identifies it is where it came from and the last answer.
                let mut h = std::collections::hash_map::DefaultHasher::new();
                if chance {
                    (game.fingerprint(), i).hash(&mut h);
                } else {
                    next.fingerprint().hash(&mut h);
                }
                if seen.insert(h.finish() ^ 0x5bd1_e995) {
                    out.push(prefix.clone());
                }
            }
            prefix.pop();
        }
    }
    let mut out = vec![];
    let mut seen = HashSet::new();
    walk(game, me, &mut vec![], &mut out, &mut seen);
    out
}

fn replay(world: &Game, sequence: &[usize]) -> Game {
    let mut game = world.clone();
    for &i in sequence {
        game.apply(i);
    }
    game
}

/// Each seat's score minus the best other seat's.
fn leaf_value(game: &Game) -> [f64; MAX_SEATS] {
    let scores = game.scores();
    let mut v = [0.0; MAX_SEATS];
    for (s, &mine) in scores.iter().enumerate() {
        let best_other = scores
            .iter()
            .enumerate()
            .filter(|&(t, _)| t != s)
            .map(|(_, &x)| x)
            .max()
            .unwrap_or(0);
        v[s] = mine as f64 - best_other as f64;
    }
    v
}

struct Edge {
    /// The answer (an index into the node's options) this edge stands for; unused at the root.
    answer: usize,
    child: Option<usize>,
    visits: u32,
    sum: [f64; MAX_SEATS],
    /// The position this edge leads to, when already computed (root edges).
    ready: Option<Game>,
}

struct Node {
    state: Game,
    player: usize,
    edges: Vec<Edge>,
    visits: u32,
}

fn make_node(state: Game) -> Node {
    let (player, edges) = match state.pending() {
        Some(d) => (
            d.player as usize,
            (0..d.options.len())
                .map(|answer| Edge {
                    answer,
                    child: None,
                    visits: 0,
                    sum: [0.0; MAX_SEATS],
                    ready: None,
                })
                .collect(),
        ),
        None => (0, vec![]),
    };
    Node {
        state,
        player,
        edges,
        visits: 0,
    }
}

/// Grow one world's tree from the root position, whose edges are the given clumps. Returns the mean value (from
/// `me`'s side) of each clump, or None where the clump was never tried.
fn search_world(
    world: &Game,
    me: usize,
    clump_list: &[Vec<usize>],
    config: &Config,
    rng: &mut Rng,
) -> Vec<Option<f64>> {
    let mut root = make_node(world.clone());
    root.edges = clump_list
        .iter()
        .map(|sequence| Edge {
            answer: 0,
            child: None,
            visits: 0,
            sum: [0.0; MAX_SEATS],
            ready: Some(replay(world, sequence)),
        })
        .collect();
    root.player = me;
    let mut nodes = vec![root];
    for _ in 0..config.iterations.max(clump_list.len()) {
        let mut path: Vec<(usize, usize)> = vec![];
        let mut at = 0;
        let value = loop {
            let node = &nodes[at];
            if node.edges.is_empty() {
                let mut end = node.state.clone();
                roll_out(&mut end, config.rollout, rng);
                break leaf_value(&end);
            }
            let unvisited: Vec<usize> = (0..node.edges.len())
                .filter(|&e| node.edges[e].child.is_none())
                .collect();
            let edge = if !unvisited.is_empty() {
                unvisited[rng.below(unvisited.len())]
            } else {
                let log_n = (node.visits.max(1) as f64).ln();
                let player = node.player;
                (0..node.edges.len())
                    .max_by(|&a, &b| {
                        let score = |e: usize| {
                            let edge = &node.edges[e];
                            edge.sum[player] / edge.visits as f64
                                + config.exploration * (log_n / edge.visits as f64).sqrt()
                        };
                        score(a).total_cmp(&score(b))
                    })
                    .unwrap()
            };
            path.push((at, edge));
            match nodes[at].edges[edge].child {
                Some(child) => at = child,
                None => {
                    let state = match nodes[at].edges[edge].ready.take() {
                        Some(state) => state,
                        None => {
                            let mut state = nodes[at].state.clone();
                            state.apply(nodes[at].edges[edge].answer);
                            state
                        }
                    };
                    let mut end = state.clone();
                    roll_out(&mut end, config.rollout, rng);
                    let value = leaf_value(&end);
                    nodes.push(make_node(state));
                    let child = nodes.len() - 1;
                    nodes[at].edges[edge].child = Some(child);
                    break value;
                }
            }
        };
        for (node, edge) in path {
            nodes[node].visits += 1;
            let e = &mut nodes[node].edges[edge];
            e.visits += 1;
            for (sum, v) in e.sum.iter_mut().zip(value.iter()) {
                *sum += v;
            }
        }
    }
    nodes[0]
        .edges
        .iter()
        .map(|e| (e.visits > 0).then(|| e.sum[me] / e.visits as f64))
        .collect()
}

/// Search from the position `game` (a decision of some player is pending, and that player is searching).
pub fn search(game: &Game, config: &Config, seed: u64) -> SearchResult {
    let me = game.pending().expect("a decision is pending").player as usize;
    let mut clump_list = clumps(game, me);
    let clumps_found = clump_list.len();
    if clumps_found > config.max_clumps {
        clump_list = sample_clumps(clump_list, config.max_clumps, 0, &mut Rng::new(seed ^ 0x5EED));
    }
    let worlds = make_worlds(game, me, config.min_worlds, seed);
    let mut rng = Rng::new(seed ^ 0xA5A5_5A5A);
    let mut total = vec![0.0; clump_list.len()];
    let mut count = vec![0u32; clump_list.len()];
    for world in &worlds {
        for (i, q) in search_world(world, me, &clump_list, config, &mut rng)
            .into_iter()
            .enumerate()
        {
            if let Some(q) = q {
                total[i] += q;
                count[i] += 1;
            }
        }
    }
    let options: Vec<RootOption> = clump_list
        .into_iter()
        .enumerate()
        .map(|(i, sequence)| RootOption {
            sequence,
            value: if count[i] > 0 {
                total[i] / count[i] as f64
            } else {
                f64::NEG_INFINITY
            },
        })
        .collect();
    let best = (0..options.len())
        .max_by(|&a, &b| options[a].value.total_cmp(&options[b].value))
        .unwrap();
    SearchResult {
        options,
        best,
        worlds: worlds.len(),
        clumps_found,
    }
}

/// Choose `budget` of the clumps without letting a crowd of similar ones squeeze out a rare kind: the budget is
/// shared out evenly among the different answers at decision number `depth` (smaller groups getting all of what
/// they have and the rest of the budget going to the bigger ones), and each group is then divided the same way
/// at the next decision. So every action, every bird to play, every habitat for it, and so on, stays represented
/// however many ways there are to chain brown powers afterwards.
pub fn sample_clumps(list: Vec<Vec<usize>>, budget: usize, depth: usize, rng: &mut Rng) -> Vec<Vec<usize>> {
    if list.len() <= budget {
        return list;
    }
    let mut groups: Vec<(Option<usize>, Vec<Vec<usize>>)> = vec![];
    for clump in list {
        let key = clump.get(depth).copied();
        match groups.iter_mut().find(|(k, _)| *k == key) {
            Some((_, members)) => members.push(clump),
            None => groups.push((key, vec![clump])),
        }
    }
    if groups.len() == 1 {
        let (key, mut members) = groups.pop().unwrap();
        if key.is_none() {
            rng.shuffle(&mut members);
            members.truncate(budget);
            return members;
        }
        return sample_clumps(members, budget, depth + 1, rng);
    }
    groups.sort_by_key(|(_, members)| members.len());
    let mut left = budget;
    let mut out = vec![];
    let count = groups.len();
    for (i, (_, members)) in groups.into_iter().enumerate() {
        let share = left / (count - i);
        let take = members.len().min(share.max(1)).min(left);
        left -= take;
        out.extend(sample_clumps(members, take, depth + 1, rng));
    }
    out
}

/// A bot that searches with [`search`] and plays out the chosen clump before searching again.
pub struct MctsBot {
    pub config: Config,
    seed: u64,
    plan: VecDeque<usize>,
    planned_at: (u32, u8, u16),
}

impl MctsBot {
    pub fn new(config: Config, seed: u64) -> MctsBot {
        MctsBot {
            config,
            seed,
            plan: VecDeque::new(),
            planned_at: (0, 0, 0),
        }
    }
}

impl Bot for MctsBot {
    fn decide(&mut self, game: &Game) -> usize {
        let now = (game.chance_count, game.round, game.turn);
        if let (true, Some(i)) = (now == self.planned_at, self.plan.front().copied()) {
            self.plan.pop_front();
            return i;
        }
        self.seed = self.seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let result = search(game, &self.config, self.seed);
        let sequence = &result.options[result.best].sequence;
        self.plan = sequence[1..].iter().copied().collect();
        self.planned_at = now;
        sequence[0]
    }
}
