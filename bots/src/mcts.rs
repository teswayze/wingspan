//! Monte Carlo tree search over stratified worlds.
//!
//! Each world is a complete game (deck order, opponents' hands and future dice are all fixed), so inside a world
//! every player sees everything and the game is deterministic. Leaves are valued by playing the game on with
//! random decisions (see [`Rollout`]) and scoring each seat as its score minus the best other seat's.
//!
//! The searching player's own decisions, up to the first thing the real game has not settled (a deck draw, a dice
//! roll, or another player's decision), form a single UCT tree shared by every world: an option's value is the
//! average over all worlds, and so over the chance that follows it. Past that point each world grows a tree of
//! its own, in which opponents maximise their own value (max-n).

use std::collections::VecDeque;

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
}

impl Default for Config {
    fn default() -> Config {
        Config {
            rollout: Rollout::None,
            min_worlds: 100,
            iterations: 200,
            exploration: 20.0,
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

/// One decision of the searching player in the tree shared by every world. Its position differs from world to
/// world only in hidden things, so as long as no chance event or other player has intervened the same answers
/// are available everywhere and what they are worth can be pooled.
struct SharedNode {
    edges: Vec<SharedEdge>,
    visits: u32,
}

struct SharedEdge {
    visits: u32,
    sum: f64,
    next: Next,
}

enum Next {
    Unvisited,
    /// Another of my decisions, still before any chance event.
    Shared(usize),
    /// Chance or another player came first, so from here each world has a tree of its own: the root of world
    /// `w`'s subtree in the arena, once it has been visited.
    Worlds(Vec<Option<usize>>),
    /// The game ended.
    End,
}

fn mine_before_chance(state: &Game, me: usize, chance: u32) -> bool {
    state.chance_count == chance && state.pending().is_some_and(|d| d.player as usize == me)
}

/// One pass of UCT through a single world's own tree, starting at `at`, backing the value up along the way.
fn world_pass(nodes: &mut Vec<Node>, at: usize, config: &Config, rng: &mut Rng) -> [f64; MAX_SEATS] {
    let mut at = at;
    let mut path: Vec<(usize, usize)> = vec![];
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
                        edge.sum[player] / edge.visits as f64 + config.exploration * (log_n / edge.visits as f64).sqrt()
                    };
                    score(a).total_cmp(&score(b))
                })
                .unwrap()
        };
        path.push((at, edge));
        match nodes[at].edges[edge].child {
            Some(child) => at = child,
            None => {
                let mut state = nodes[at].state.clone();
                state.apply(nodes[at].edges[edge].answer);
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
    value
}

/// Search from the position `game`, where a decision of some player is pending and that player is searching. My own decisions up to the first chance event or other player's move form a single tree
/// shared by all worlds, searched by UCT, so an option's value is an average over the worlds (and so over the
/// chance that follows it), not the best of many separate estimates. Past that point each world has its own tree.
pub fn search(game: &Game, config: &Config, seed: u64) -> SearchResult {
    let me = game.pending().expect("a decision is pending").player as usize;
    let worlds = make_worlds(game, me, config.min_worlds, seed);
    let mut rng = Rng::new(seed ^ 0xA5A5_5A5A);
    let chance = game.chance_count;
    let mut shared = vec![SharedNode {
        edges: vec![],
        visits: 0,
    }];
    let mut arena: Vec<Node> = vec![];
    for pass in 0..worlds.len() * config.iterations {
        let w = pass % worlds.len();
        let mut state = worlds[w].clone();
        let mut at = 0;
        let mut path: Vec<(usize, usize)> = vec![];
        let value = loop {
            if shared[at].edges.is_empty() {
                let options = state.pending().expect("a decision is pending").options.len();
                shared[at].edges = (0..options)
                    .map(|_| SharedEdge {
                        visits: 0,
                        sum: 0.0,
                        next: Next::Unvisited,
                    })
                    .collect();
            }
            let node = &shared[at];
            let unvisited: Vec<usize> = (0..node.edges.len()).filter(|&e| node.edges[e].visits == 0).collect();
            let edge = if !unvisited.is_empty() {
                unvisited[rng.below(unvisited.len())]
            } else {
                let log_n = (node.visits.max(1) as f64).ln();
                (0..node.edges.len())
                    .max_by(|&a, &b| {
                        let score = |e: usize| {
                            let edge = &node.edges[e];
                            edge.sum / edge.visits as f64 + config.exploration * (log_n / edge.visits as f64).sqrt()
                        };
                        score(a).total_cmp(&score(b))
                    })
                    .unwrap()
            };
            path.push((at, edge));
            state.apply(edge);
            if state.pending().is_none() {
                let value = leaf_value(&state)[me];
                shared[at].edges[edge].next = Next::End;
                break [value; MAX_SEATS];
            }
            if mine_before_chance(&state, me, chance) {
                match shared[at].edges[edge].next {
                    Next::Shared(child) => at = child,
                    _ => {
                        let mut end = state.clone();
                        roll_out(&mut end, config.rollout, &mut rng);
                        let value = leaf_value(&end);
                        shared.push(SharedNode {
                            edges: vec![],
                            visits: 0,
                        });
                        shared[at].edges[edge].next = Next::Shared(shared.len() - 1);
                        break value;
                    }
                }
            } else {
                let slots = match &mut shared[at].edges[edge].next {
                    Next::Worlds(slots) => slots,
                    next => {
                        *next = Next::Worlds(vec![None; worlds.len()]);
                        let Next::Worlds(slots) = next else { unreachable!() };
                        slots
                    }
                };
                match slots[w] {
                    Some(root) => break world_pass(&mut arena, root, config, &mut rng),
                    None => {
                        let mut end = state.clone();
                        roll_out(&mut end, config.rollout, &mut rng);
                        let value = leaf_value(&end);
                        arena.push(make_node(state));
                        slots[w] = Some(arena.len() - 1);
                        break value;
                    }
                }
            }
        };
        for (node, edge) in path {
            shared[node].visits += 1;
            let e = &mut shared[node].edges[edge];
            e.visits += 1;
            e.sum += value[me];
        }
    }
    // Report each root option with the line of play that was searched most under it.
    let root = &shared[0];
    let options: Vec<RootOption> = root
        .edges
        .iter()
        .enumerate()
        .map(|(first, edge)| {
            let mut sequence = vec![first];
            let mut next = &edge.next;
            while let Next::Shared(id) = next {
                let node = &shared[*id];
                let Some(best) = (0..node.edges.len()).max_by_key(|&e| node.edges[e].visits) else {
                    break;
                };
                if node.edges[best].visits == 0 {
                    break;
                }
                sequence.push(best);
                next = &node.edges[best].next;
            }
            RootOption {
                sequence,
                value: if edge.visits > 0 {
                    edge.sum / edge.visits as f64
                } else {
                    f64::NEG_INFINITY
                },
            }
        })
        .collect();
    let best = (0..root.edges.len()).max_by_key(|&e| root.edges[e].visits).unwrap();
    SearchResult {
        options,
        best,
        worlds: worlds.len(),
    }
}

/// A bot that searches with [`search`] and plays out the chosen line (its decisions up to the next chance event or
/// other player's move) before searching again.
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
