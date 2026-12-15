import json
import random

import pytest
from support import player_state_after_a_round

from wingspan.position_value.features import COLUMNS, LINEAR_FEATURES, design_row, features
from wingspan.position_value.fit import (
    collect,
    fit_report,
    fit_round,
    marginal_values,
    play_and_record,
    write_coefficients,
)
from wingspan.position_value.inference import PositionValueModel


def test_one_row_per_player_per_round_for_the_first_three_rounds():
    rows = play_and_record(seed=1, num_players=3)
    assert [round_number for round_number, _, _ in rows] == [1, 1, 1, 2, 2, 2, 3, 3, 3]
    for _, feats, gain in rows:
        assert set(feats) == set(LINEAR_FEATURES)
        assert isinstance(gain, int)  # can be negative: some bonus cards lose points


def test_collect_records_every_game_across_processes():
    rows = collect(3, 2, chunk=2)
    assert len(rows) == 3 * 2 * 3
    assert sorted({round_number for round_number, _, _ in rows}) == [1, 2, 3]


def planted_rows(rng: random.Random, gain, round_number: int = 1) -> list:
    rows = []
    for _ in range(3000):
        feats = {name: float(rng.randint(0, 8)) for name in LINEAR_FEATURES}
        rows.append((round_number, feats, gain(feats)))
    return rows


def test_the_fit_recovers_a_planted_curve_and_reads_off_its_marginal_values():
    rows = planted_rows(random.Random(1), lambda f: 1.0 + 2.0 * f["food"] ** 0.5 + 0.5 * f["hand"] - f["bonus_cards"])
    fit = fit_round(rows, 1)
    assert fit.r_squared == pytest.approx(1.0)
    values = marginal_values(fit)
    assert values["food"][0] == pytest.approx(2.0, abs=1e-6)  # 2 * (sqrt(1) - sqrt(0))
    assert values["food"][3] == pytest.approx(2.0 * (2 - 3**0.5), abs=1e-6)  # the 4th food is worth less than the 1st
    assert values["hand"] == pytest.approx([0.5] * 6, abs=1e-6)
    assert values["bonus_cards"] == pytest.approx([-1.0] * 6, abs=1e-6)  # linear only


def three_rounds_of_planted_rows(rng: random.Random) -> list:
    return [
        row
        for round_number in (1, 2, 3)
        for row in planted_rows(rng, lambda f, r=round_number: r * f["food"] + 0.5 * f["eggs"] ** 0.5, round_number)
    ]


def test_the_report_has_a_line_for_every_column_in_every_round():
    lines = fit_report(three_rounds_of_planted_rows(random.Random(2))).splitlines()
    for column in COLUMNS:
        assert sum(line.startswith(f"    {column} ") for line in lines) == 3


def test_coefficients_written_to_json_give_the_fitted_predictions_back(tmp_path):
    rows = three_rounds_of_planted_rows(random.Random(3))
    path = tmp_path / "coefficients.json"
    write_coefficients(rows, num_games=123, num_players=2, path=path)

    data = json.loads(path.read_text())
    assert data["columns"] == COLUMNS and data["num_games"] == 123 and data["num_players"] == 2

    player_state = player_state_after_a_round()
    row = design_row(features(player_state))
    model = PositionValueModel.from_file(path)
    for round_number in (1, 2, 3):
        fit = fit_round(rows, round_number)
        assert model.expected_gain(player_state, round_number) == pytest.approx(float(fit.coefficients @ row))
