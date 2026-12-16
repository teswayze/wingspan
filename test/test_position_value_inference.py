import json
import random
import subprocess
import sys

import pytest
from support import player_state_after_a_round

from wingspan.position_value.features import COLUMNS, LINEAR_FEATURES, Resources
from wingspan.position_value.inference import PositionValueModel


def write_model(path, coefficients_by_round, columns=COLUMNS):
    data = {
        "columns": columns,
        "rounds": {str(r): {"coefficients": c} for r, c in coefficients_by_round.items()},
    }
    path.write_text(json.dumps(data))


def coefficients(seed: int) -> list[float]:
    return [seed + 0.1 * i - 0.37 * (i % 3) for i in range(len(COLUMNS))]


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "coefficients.json"
    write_model(path, {1: coefficients(1), 2: coefficients(2), 3: coefficients(3)})
    return PositionValueModel.from_file(path)


def random_resources(rng: random.Random) -> Resources:
    return Resources(**{name: rng.randint(0, 7) for name in LINEAR_FEATURES})


def test_value_is_the_dot_product_of_the_round_coefficients_and_the_design_row(model):
    resources = random_resources(random.Random(0))
    row = resources.design_row()
    for round_number in (1, 2, 3):
        expected = sum(c * v for c, v in zip(coefficients(round_number), row))
        assert model.value(resources, round_number) == pytest.approx(expected)


def test_delta_is_the_difference_of_values_without_evaluating_either(model):
    rng = random.Random(1)
    for _ in range(200):
        resources = random_resources(rng)
        names = rng.sample(LINEAR_FEATURES, rng.randint(1, 4))
        changes = {name: rng.randint(-getattr(resources, name), 5) for name in names}
        for round_number in (1, 2, 3, 4):
            expected = model.value(resources.plus(**changes), round_number) - model.value(resources, round_number)
            assert model.delta(resources, round_number, **changes) == pytest.approx(expected)


def test_delta_of_nothing_is_zero(model):
    assert model.delta(random_resources(random.Random(2)), 2) == 0.0


def test_a_resource_with_a_square_root_term_has_diminishing_returns():
    only_sqrt_food = [0.0] * len(COLUMNS)
    only_sqrt_food[COLUMNS.index("sqrt(food)")] = 2.0
    model = PositionValueModel({1: only_sqrt_food, 2: only_sqrt_food, 3: only_sqrt_food})
    gains = [model.delta(Resources(food=n), 1, food=1) for n in range(5)]
    assert gains == sorted(gains, reverse=True)
    assert gains[0] == pytest.approx(2.0) and gains[3] == pytest.approx(2.0 * (2 - 3**0.5))


def test_a_resource_without_a_square_root_term_has_a_constant_value():
    only_linear_bonus = [0.0] * len(COLUMNS)
    only_linear_bonus[COLUMNS.index("bonus_cards")] = 0.7
    model = PositionValueModel({1: only_linear_bonus, 2: only_linear_bonus, 3: only_linear_bonus})
    assert model.delta(Resources(bonus_cards=1), 1, bonus_cards=2) == pytest.approx(1.4)


def test_delta_rejects_losing_more_than_you_have_and_unknown_resources(model):
    with pytest.raises(ValueError, match="fewer than 0"):
        model.delta(Resources(food=1), 1, food=-2)
    with pytest.raises(ValueError, match="Not resources"):
        model.delta(Resources(), 1, gold=1)


def test_expected_gain_and_final_score_of_a_real_player(model):
    player_state = player_state_after_a_round()
    assert model.expected_gain(player_state, 2) == pytest.approx(model.value(Resources.of(player_state), 2))
    assert model.expected_final_score(player_state, 2) == pytest.approx(
        player_state.end_of_game_score() + model.expected_gain(player_state, 2)
    )


def test_nothing_is_left_to_gain_after_the_last_round(model):
    player_state = player_state_after_a_round()
    assert model.value(Resources.of(player_state), 4) == 0.0
    assert model.expected_final_score(player_state, 4) == player_state.end_of_game_score()


def test_there_is_no_position_before_round_one(model):
    with pytest.raises(ValueError, match="round 1"):
        model.value(Resources(), 0)
    with pytest.raises(ValueError, match="round 1"):
        model.delta(Resources(), 0, food=1)


def test_a_file_fitted_with_other_features_is_rejected(tmp_path):
    path = tmp_path / "old.json"
    write_model(path, {1: coefficients(1), 2: coefficients(2), 3: coefficients(3)}, columns=COLUMNS[:-1])
    with pytest.raises(ValueError, match="fit"):
        PositionValueModel.from_file(path)


def test_a_missing_round_or_the_wrong_number_of_coefficients_is_rejected():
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
