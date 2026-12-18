"""Text views of the game state for the terminal player. Each function returns a string and never prints."""

from wingspan.bird import Habitat
from wingspan.board import Board, PlayerState
from wingspan.food import Food
from wingspan.game import PlayerView
from wingspan.goal import GoalBoardColor
from wingspan.terminal.render import render_bird, side_by_side

DEFAULT_TERMINAL_WIDTH = 214


def _heading(text: str) -> str:
    return f"== {text} " + "=" * max(0, 60 - len(text) - 4)


def _food_summary(food: list[Food]) -> str:
    counts = [f"{f.name} {food.count(f)}" for f in Food if f in food]
    return ", ".join(counts) if counts else "none"


def render_bird_cards(birds, width: int) -> str:
    return side_by_side([render_bird(bird) for bird in birds], max_width=width) if birds else "(none)"


def render_bonus_cards(bonus_cards, player_state: PlayerState | None = None) -> str:
    if player_state is None:
        return "\n".join(f"\n{card.name}\n{card.description()}" for card in bonus_cards)
    return "\n".join(
        f"\n{card.name} (currently worth {card.score(player_state)} points)\n{card.description()}"
        for card in bonus_cards
    )


def render_common(view: PlayerView, width: int = DEFAULT_TERMINAL_WIDTH) -> str:
    """The bird tray, the birdfeeder and the end of round goals."""
    dice = [die.name for die in view.birdfeeder.dice]
    goal_rules = {
        GoalBoardColor.BLUE: "casual board: 1 point per item, up to 5",
        GoalBoardColor.GREEN: "competitive board: points for 1st, 2nd and 3rd place",
    }[view.goal_board_color]

    lines = [_heading("Bird tray"), render_bird_cards(view.bird_tray, width), ""]
    lines += [_heading("Birdfeeder"), ", ".join(dice) if dice else "(empty)", ""]
    lines += [_heading(f"End of round goals ({goal_rules})")]
    for i, goal in enumerate(view.end_of_round_goals, start=1):
        marker = ">" if i == view.current_round else " "
        status = " (scored)" if i < view.current_round else ""
        lines.append(f"{marker} Round {i}: {goal.description()}{status}")
    return "\n".join(lines)


def render_resources(view: PlayerView) -> str:
    """Food, cards in hand, actions left and goal points for every player, starting with you."""
    own = view.own_player_state
    rows = [
        (
            f"{own.player.name()} (you)",
            _food_summary(own.food),
            len(own.birds_in_hand),
            len(own.bonus_cards),
            own.actions_left,
            own.end_of_round_scores,
            own.board.num_eggs(),
            own.board.num_cached(),
            own.board.num_tucked(),
        ),
    ]
    rows += [
        (
            other.name,
            _food_summary(other.food),
            other.num_birds_in_hand,
            other.num_bonus_cards,
            other.actions_left,
            other.end_of_round_scores,
            other.board.num_eggs(),
            other.board.num_cached(),
            other.board.num_tucked(),
        )
        for other in view.other_player_states
    ]

    lines = [_heading("Resources")]
    for name, food, birds, bonus, actions, scores, eggs, cached, tucked in rows:
        goals = f"{sum(scores)} ({'+'.join(str(s) for s in scores)})" if scores else "0"
        lines.append(
            f"{name}\n"
            f"    Food: {food}\n"
            f"    Hand: {birds} bird card{'s' if birds != 1 else ''}, {bonus} bonus card{'s' if bonus != 1 else ''}\n"
            f"    Actions left: {actions}    Goal points so far: {goals}\n"
            f"    Eggs: {eggs}    Cached: {cached}    Tucked: {tucked}"
        )
    return "\n".join(lines)


def render_board(owner: str, board: Board, width: int = DEFAULT_TERMINAL_WIDTH) -> str:
    lines = [_heading(f"{owner}'s board ({len(board.all_birds())} birds, {board.num_eggs()} eggs)")]
    for habitat in Habitat:
        row = board.rows[habitat]
        lines.append(f"\n{habitat.name} ({len(row)}/5)")
        if row:
            lines.append(side_by_side([render_bird(bs.bird, bs) for bs in row], max_width=width))
        else:
            lines.append("(empty)")
    return "\n".join(lines)


def find_player_board(view: PlayerView, query: str) -> tuple[str, Board] | str:
    """Look a player up by name (case-insensitive, unique prefix is enough). Returns (name, board) or an error."""
    own = view.own_player_state
    candidates = [(own.player.name(), own.board)] + [(other.name, other.board) for other in view.other_player_states]
    query = query.strip().lower()
    if query in ("", "me", "my", "own", "mine", "self"):
        return candidates[0]

    exact = [c for c in candidates if c[0].lower() == query]
    matches = exact or [c for c in candidates if c[0].lower().startswith(query)]
    if len(matches) == 1:
        return matches[0]
    names = ", ".join(name for name, _ in candidates)
    if not matches:
        return f"No player called '{query}'. Players: {names}"
    return f"'{query}' matches more than one player ({', '.join(name for name, _ in matches)}). Type more of the name."


def render_hand(view: PlayerView, width: int = DEFAULT_TERMINAL_WIDTH) -> str:
    own = view.own_player_state
    lines = [_heading("Your bird cards"), render_bird_cards(own.birds_in_hand, width)]
    playable = [bird.name for bird in own.birds_in_hand if own.can_play_bird(bird)]
    if own.birds_in_hand:
        lines.append(f"Playable now: {', '.join(playable) if playable else 'none'}")

    lines += ["", _heading("Your bonus cards")]
    if not own.bonus_cards:
        lines.append("(none)")
    else:
        lines.append(render_bonus_cards(own.bonus_cards, player_state=own))
    return "\n".join(lines)


def render_discard(view: PlayerView, width: int = DEFAULT_TERMINAL_WIDTH) -> str:
    """Everything in the discard piles (these cards come back when a deck runs out)."""
    if len(view.discarded_birds) == 0:
        bird_card_part = "No discarded birds"
    else:
        bird_card_part = f"{len(view.discarded_birds)} discarded birds\n" + render_bird_cards(
            view.discarded_birds, width
        )

    if len(view.discarded_bonus_cards) == 0:
        bc_part = "No discarded bonus cards"
    else:
        bc_part = f"{len(view.discarded_bonus_cards)} discarded bonus cards\n" + render_bonus_cards(
            view.discarded_bonus_cards
        )

    return bird_card_part + "\n" + bc_part


def render_engine_scores(names: list[str], means: list[float], win_rates: list[float], rollouts: int, best: int) -> str:
    """What the engine made of each option: its average final score margin over the best opponent, and its win rate"""
    lines = [f"Engine ({rollouts} rollouts per option):  average final margin, share of rollouts won"]
    for i, (name, mean, win_rate) in enumerate(zip(names, means, win_rates)):
        marker = "*" if i == best else " "
        lines.append(f"{marker} {i + 1} {name}: {mean:+.1f}, {win_rate:.0%}")
    lines.append(f"The engine would choose {best + 1}.")
    return "\n".join(lines)
