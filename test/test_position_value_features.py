from support import player_state_after_a_round

from wingspan.position_value.features import COLUMNS, LINEAR_FEATURES, SQRT_FEATURES, design_row, features
from wingspan.position_value.inference import PositionValueModel  # noqa: F401  (imports must not need numpy)


def test_every_feature_but_bonus_cards_also_gets_a_square_root():
    assert "bonus_cards" not in SQRT_FEATURES
    assert COLUMNS == ["intercept"] + LINEAR_FEATURES + [f"sqrt({name})" for name in SQRT_FEATURES]
    assert len(COLUMNS) == 1 + 9 + 8


def test_design_row_lines_up_with_the_columns():
    row = design_row({name: 4.0 for name in LINEAR_FEATURES})
    assert len(row) == len(COLUMNS)
    assert row[0] == 1.0
    assert row[COLUMNS.index("food")] == 4.0
    assert row[COLUMNS.index("sqrt(food)")] == 2.0


def test_features_of_a_real_player():
    player_state = player_state_after_a_round()
    feats = features(player_state)
    assert set(feats) == set(LINEAR_FEATURES)
    assert feats["hand"] == len(player_state.birds_in_hand)
    assert feats["bonus_cards"] == len(player_state.bonus_cards)
    assert feats["birds_forest"] + feats["birds_grassland"] + feats["birds_wetlands"] == len(
        player_state.board.all_birds()
    )
