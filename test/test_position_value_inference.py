import json
import subprocess
import sys

import pytest
from support import player_state_after_a_round

from wingspan.position_value.features import COLUMNS, design_row, features
from wingspan.position_value.inference import PositionValueModel


def write_model(path, coefficients_by_round, columns=COLUMNS):
    data = {
        "columns": columns,
        "rounds": {str(r): {"coefficients": c} for r, c in coefficients_by_round.items()},
    }
    path.write_text(json.dumps(data))


def coefficients(seed: int) -> list[float]:
    return [seed + 0.1 * i for i in range(len(COLUMNS))]


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "coefficients.json"
    write_model(path, {1: coefficients(1), 2: coefficients(2), 3: coefficients(3)})
    return PositionValueModel.from_file(path)


def test_the_expected_gain_is_the_dot_product_of_the_round_coefficients_and_the_design_row(model):
    player_state = player_state_after_a_round()
    row = design_row(features(player_state))
    for round_number in (1, 2, 3):
        expected = sum(c * v for c, v in zip(coefficients(round_number), row))
        assert model.expected_gain(player_state, round_number) == pytest.approx(expected)


def test_the_expected_final_score_adds_the_gain_to_the_score_so_far(model):
    player_state = player_state_after_a_round()
    assert model.expected_final_score(player_state, 2) == pytest.approx(
        player_state.end_of_game_score() + model.expected_gain(player_state, 2)
    )


def test_nothing_is_left_to_gain_after_the_last_round(model):
    player_state = player_state_after_a_round()
    assert model.expected_gain(player_state, 4) == 0.0
    assert model.expected_final_score(player_state, 4) == player_state.end_of_game_score()


def test_there_is_no_position_before_round_one(model):
    with pytest.raises(ValueError, match="round 1"):
        model.expected_gain(player_state_after_a_round(), 0)


def test_a_file_fitted_with_other_features_is_rejected(tmp_path):
    path = tmp_path / "old.json"
    write_model(path, {1: coefficients(1), 2: coefficients(2), 3: coefficients(3)}, columns=COLUMNS[:-1])
    with pytest.raises(ValueError, match="fit"):
        PositionValueModel.from_file(path)


def test_a_missing_round_or_the_wrong_number_of_coefficients_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="round 3"):
        PositionValueModel({1: coefficients(1), 2: coefficients(2)})
    with pytest.raises(ValueError, match="wrong number"):
        PositionValueModel({1: coefficients(1), 2: coefficients(2), 3: [1.0]})


def test_the_committed_coefficients_load():
    model = PositionValueModel.from_file()
    assert sorted(model.coefficients_by_round) == [1, 2, 3]


def test_inference_does_not_import_numpy():
    script = "import sys; sys.modules['numpy'] = None; import wingspan.position_value.inference"
    subprocess.run([sys.executable, "-c", script], check=True)
