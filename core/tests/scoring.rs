use wingspan_core::board::Board;
use wingspan_core::cards::{BIRDS, BONUS_CARDS, NUM_BIRDS};
use wingspan_core::score::*;
use wingspan_core::types::*;

fn bird(name: &str) -> u8 {
    BIRDS
        .iter()
        .position(|b| b.name == name)
        .unwrap_or_else(|| panic!("no bird {name}")) as u8
}

fn bonus(name: &str) -> usize {
    BONUS_CARDS
        .iter()
        .position(|b| b.name == name)
        .unwrap_or_else(|| panic!("no bonus card {name}"))
}

fn board_of(rows: [&[&str]; 3]) -> Board {
    let mut board = Board::default();
    for (h, names) in Habitat::ALL.iter().zip(rows) {
        for n in names {
            board.place(*h, bird(n));
        }
    }
    board
}

#[test]
fn card_tables_are_complete_and_consistent() {
    assert_eq!(NUM_BIRDS, 180);
    assert_eq!(BONUS_CARDS.len(), 26);
    for b in BIRDS.iter() {
        assert!(!b.habitats.is_empty(), "{} has no habitat", b.name);
        assert!(b.nest_size <= 6 && b.wingspan > 0 || b.wingspan == 0, "{}", b.name);
    }
    let mut names: Vec<_> = BIRDS.iter().map(|b| b.name).collect();
    names.sort();
    names.dedup();
    assert_eq!(names.len(), NUM_BIRDS, "bird names are unique");
}

#[test]
fn known_birds_match_their_cards() {
    let acorn = &BIRDS[bird("ACORN WOODPECKER") as usize];
    assert_eq!(acorn.points, 5);
    assert_eq!(acorn.nest, NestType::Cavity);
    assert_eq!(acorn.nest_size, 4);
    assert_eq!(acorn.habitats, &[Habitat::Forest]);
}

#[test]
fn final_score_adds_birds_eggs_cache_tuck_bonus_and_goals() {
    let mut board = board_of([&["ACORN WOODPECKER"], &[], &[]]);
    board.rows[0][0].eggs = 3;
    board.rows[0][0].cached = 2;
    board.rows[0][0].tucked = 4;
    // 5 bird points + 3 eggs + 2 cached + 4 tucked + 7 from goals; ECOLOGIST: min row is empty -> 0.
    assert_eq!(final_score(&board, &[bonus("ECOLOGIST")], 0, 7), 5 + 3 + 2 + 4 + 7);
}

#[test]
fn ecologist_scores_two_per_bird_in_the_smallest_habitat() {
    let board = board_of([
        &["ACORN WOODPECKER", "AMERICAN AVOCET"],
        &["AMERICAN AVOCET"],
        &["AMERICAN AVOCET", "ACORN WOODPECKER"],
    ]);
    assert_eq!(bonus_points(bonus("ECOLOGIST"), &board, 0), 2);
}

#[test]
fn tiered_cards_score_the_highest_tier_reached() {
    // VISIONARY LEADER: 5 cards in hand -> 4, 8 -> 7 (card text).
    let empty = Board::default();
    let c = bonus("VISIONARY LEADER");
    assert_eq!([4, 5, 7, 8, 12].map(|n| bonus_points(c, &empty, n)), [0, 4, 4, 7, 7]);
}

#[test]
fn egg_cards_count_birds_with_enough_eggs() {
    let mut board = board_of([&["ACORN WOODPECKER", "AMERICAN AVOCET"], &[], &[]]);
    board.rows[0][0].eggs = 4;
    board.rows[0][1].eggs = 3;
    assert_eq!(bonus_points(bonus("BREEDING MANAGER"), &board, 0), 1);
    board.rows[0][1].eggs = 5;
    assert_eq!(bonus_points(bonus("BREEDING MANAGER"), &board, 0), 2);
}

#[test]
fn star_nests_count_as_every_nest_type() {
    let star = BIRDS
        .iter()
        .position(|b| b.nest == NestType::Star)
        .expect("a star nest bird exists") as u8;
    let mut board = Board::default();
    board.place(Habitat::Forest, star);
    board.rows[0][0].eggs = 1;
    for t in [NestType::Platform, NestType::Bowl, NestType::Cavity, NestType::Ground] {
        assert_eq!(goal_count(Goal::EggsInNestType(t), &board), 1);
        assert_eq!(goal_count(Goal::NestsOfTypeWithEgg(t), &board), 1);
    }
}

#[test]
fn sets_of_eggs_is_the_fewest_in_any_habitat() {
    let mut board = board_of([&["ACORN WOODPECKER"], &["AMERICAN AVOCET"], &["AMERICAN AVOCET"]]);
    board.rows[0][0].eggs = 3;
    board.rows[1][0].eggs = 2;
    assert_eq!(goal_count(Goal::SetsOfEggsInEachHabitat, &board), 0);
    board.rows[2][0].eggs = 1;
    assert_eq!(goal_count(Goal::SetsOfEggsInEachHabitat, &board), 1);
}

#[test]
fn green_board_awards_placement_points() {
    // Round 1, three players: 4 / 1 / 0.
    assert_eq!(goal_points(GoalBoard::Green, 1, &[2, 5, 3]), vec![0, 4, 1]);
    // Round 4, four players: 7 / 4 / 3 / 0.
    assert_eq!(goal_points(GoalBoard::Green, 4, &[1, 2, 3, 4]), vec![0, 3, 4, 7]);
    // Two players: first and second only.
    assert_eq!(goal_points(GoalBoard::Green, 3, &[6, 2]), vec![6, 3]);
}

#[test]
fn green_board_ties_split_the_places_they_occupy_rounding_down() {
    // Round 1: tie for first splits 4 + 1 = 5 -> 2 each; third place gets 0 (places 4/1/0).
    assert_eq!(goal_points(GoalBoard::Green, 1, &[5, 5, 1]), vec![2, 2, 0]);
    // Round 2: three-way tie splits 5 + 2 + 1 = 8 -> 2 each.
    assert_eq!(goal_points(GoalBoard::Green, 2, &[3, 3, 3]), vec![2, 2, 2]);
    // Tie for second takes the second and third place points: (2 + 1) / 2 = 1.
    assert_eq!(goal_points(GoalBoard::Green, 2, &[4, 2, 2]), vec![5, 1, 1]);
}

#[test]
fn green_board_scores_nothing_for_zero() {
    assert_eq!(goal_points(GoalBoard::Green, 2, &[0, 0, 0]), vec![0, 0, 0]);
    assert_eq!(goal_points(GoalBoard::Green, 2, &[3, 0]), vec![5, 0]);
}

#[test]
fn five_players_only_three_places_score() {
    assert_eq!(goal_points(GoalBoard::Green, 1, &[5, 4, 3, 2, 1]), vec![4, 1, 0, 0, 0]);
}

/// How many of the 180 birds each name- or attribute-based bonus card counts. The same table as the Python
/// `test_matching_bird_counts_handshake_with_wingsearch` test (Breeding Manager and Oologist depend on eggs).
#[test]
fn bonus_cards_match_the_expected_number_of_birds() {
    use wingspan_core::cards::{BIRDS, BONUS_CARDS};
    use wingspan_core::types::BonusRule;
    let expected = [
        ("ANATOMIST", 44),
        ("BACKYARD BIRDER", 77),
        ("BIRD COUNTER", 27),
        ("BIRD FEEDER", 78),
        ("CARTOGRAPHER", 38),
        ("ENCLOSURE BUILDER", 59),
        ("FALCONER", 23),
        ("FISHERY MANAGER", 31),
        ("FOOD WEB EXPERT", 19),
        ("FORESTER", 44),
        ("HISTORIAN", 20),
        ("LARGE BIRD SPECIALIST", 61),
        ("NEST BOX BUILDER", 57),
        ("OMNIVORE EXPERT", 31),
        ("PASSERINE SPECIALIST", 63),
        ("PHOTOGRAPHER", 63),
        ("PLATFORM BUILDER", 56),
        ("PRAIRIE MANAGER", 33),
        ("RODENTOLOGIST", 26),
        ("VITICULTURALIST", 38),
        ("WETLAND SCIENTIST", 48),
        ("WILDLIFE GARDENER", 57),
    ];
    for (name, count) in expected {
        let card = BONUS_CARDS
            .iter()
            .find(|c| c.name == name)
            .unwrap_or_else(|| panic!("no card {name}"));
        let (BonusRule::Count { birds, .. } | BonusRule::Tiered { birds, .. }) = card.rule else {
            panic!("{name} is not a bird-count card");
        };
        let matching = (0..BIRDS.len()).filter(|&b| birds[b / 64] >> (b % 64) & 1 == 1).count();
        assert_eq!(matching, count, "{name}");
    }
}

#[test]
fn anatomist_counts_the_right_names() {
    use wingspan_core::cards::{BIRDS, BONUS_CARDS};
    use wingspan_core::types::BonusRule;
    let card = BONUS_CARDS.iter().find(|c| c.name == "ANATOMIST").unwrap();
    let BonusRule::Tiered { birds, .. } = card.rule else {
        panic!()
    };
    let counts = |name: &str| {
        let i = BIRDS
            .iter()
            .position(|b| b.name.eq_ignore_ascii_case(name))
            .unwrap_or_else(|| panic!("{name}"));
        birds[i / 64] >> (i % 64) & 1 == 1
    };
    for yes in [
        "Great Crested Flycatcher",
        "Red-bellied Woodpecker",
        "Red-breasted Merganser",
        "Black-chinned Hummingbird",
    ] {
        assert!(counts(yes), "{yes}");
    }
    // HOOD and TUFT are not in the official list of body parts, and BURROWING only ends in WING by accident.
    for no in ["Hooded Merganser", "Hooded Warbler", "Tufted Titmouse", "Burrowing Owl"] {
        assert!(!counts(no), "{no}");
    }
}
