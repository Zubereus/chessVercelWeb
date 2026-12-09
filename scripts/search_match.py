"""Run reproducible equal-time A/B matches for cumulative Alpha-Beta features."""

import argparse
import math
import random
import sys
import time
from collections import Counter
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import game_status, rebuild_game
from api.opening_book import load_opening_lines, opening_book, position_key
from src.chess_replicated.ai_thinking import AIThinkTank
from src.chess_replicated.alphabeta_fast import SearchConfig
from src.chess_replicated.enum_chess import PieceType, Team


GAME_COUNT = 200
PAIR_COUNT = GAME_COUNT // 2
TIME_PER_MOVE = 0.2
MAX_DEPTH = 8
PLY_CAP = 80
RANDOM_SEED = 20261209
FINAL_GAME_COUNT = 100
FINAL_TIME_PER_MOVE = 1.0
FINAL_PLY_CAP = 80
MATERIAL_VALUES = {
    PieceType.PAWN: 100,
    PieceType.KNIGHT: 320,
    PieceType.BISHOP: 330,
    PieceType.ROOK: 500,
    PieceType.QUEEN: 900,
    PieceType.KING: 0,
}

CONFIGS = (
    SearchConfig(False, False, False, False, False),
    SearchConfig(True, False, False, False, False),
    SearchConfig(True, True, False, False, False),
    SearchConfig(True, True, True, False, False),
    SearchConfig(True, True, True, True, False),
    SearchConfig(True, True, True, True, True),
)
STEP_NAMES = (
    "baseline",
    "MVV-LVA",
    "iterative deepening",
    "quiescence",
    "transposition table",
    "killer moves",
)


def move_request(uci):
    """Convert a UCI move into the API's replay shape for opening setup."""
    move = {"from": uci[:2], "to": uci[2:4]}
    if len(uci) == 5:
        move["promotion"] = uci[4].upper()
    return move


def starting_lines():
    """Pick 100 different valid six-to-eight-ply openings with a book continuation."""
    book = opening_book()
    candidates = list({
        tuple(line) for _, line in load_opening_lines() if 6 <= len(line) <= 8
    })
    random.Random(RANDOM_SEED).shuffle(candidates)
    selected = []
    for line in candidates:
        moves = [move_request(uci) for uci in line]
        try:
            board, history = rebuild_game({"type": "standard"}, moves)
        except ValueError:
            continue
        if position_key(board) not in book:
            continue
        if game_status(board, history)["status"] in ("checkmate", "stalemate", "draw"):
            continue
        selected.append(moves)
        if len(selected) == PAIR_COUNT:
            return selected
    raise RuntimeError(f"Only found {len(selected)} valid openings; need {PAIR_COUNT}.")


def material_balance(board):
    """Return White's material advantage in centipawns for cap adjudication."""
    white = 0
    black = 0
    for square in board.game_board:
        piece = square.getPiece()
        if piece is None:
            continue
        value = MATERIAL_VALUES[piece.getPieceType()]
        if piece.getTeam() == Team.WHITE:
            white += value
        else:
            black += value
    return white - black


def _cap_winner(board):
    """Adjudicate at the configured cap; a material lead within one pawn is a draw."""
    advantage = material_balance(board)
    if abs(advantage) <= MATERIAL_VALUES[PieceType.PAWN]:
        return None
    return "white" if advantage > 0 else "black"


def play_game(opening_moves, candidate_color, candidate_config, baseline_config,
              time_per_move=TIME_PER_MOVE, ply_cap=PLY_CAP,
              fixed_depth_baseline=False, fixed_depth_candidate=False,
              candidate_depth=MAX_DEPTH, baseline_depth=MAX_DEPTH):
    """Play one side-by-side game and gather per-side search statistics."""
    board, history = rebuild_game({"type": "standard"}, opening_moves)
    plies = len(opening_moves)
    stats = {"candidate": {"nodes": 0, "depth": 0, "moves": 0},
             "baseline": {"nodes": 0, "depth": 0, "moves": 0}}
    while plies < ply_cap:
        color = "white" if board.turn == Team.WHITE else "black"
        player = "candidate" if color == candidate_color else "baseline"
        ai = AIThinkTank(board)
        fixed_depth_search = (
            player == "baseline" and fixed_depth_baseline
        ) or (player == "candidate" and fixed_depth_candidate)
        move_id, _, depth, nodes, _ = ai.think_on(
            deepcopy(board),
            2 if fixed_depth_search else (
                candidate_depth if player == "candidate" else baseline_depth
            ),
            None if fixed_depth_search else time_per_move,
            history=dict(history),
            search_config=candidate_config if player == "candidate" else baseline_config,
        )
        move = ai.find_real_move(move_id)
        if move is None:
            status = game_status(board, history)["status"]
            if status == "checkmate":
                return ("black" if color == "white" else "white"), stats, "checkmate"
            return None, stats, status
        stats[player]["nodes"] += nodes
        stats[player]["depth"] += depth
        stats[player]["moves"] += 1
        board.makeMove(move)
        history[board.getHash()] += 1
        plies += 1
        status = game_status(board, history)["status"]
        if status == "checkmate":
            return color, stats, "checkmate"
        if status in ("stalemate", "draw"):
            return None, stats, status
    return _cap_winner(board), stats, "adjudication"


def _summary(wins, draws, losses):
    """Calculate score, logistic Elo, and a delta-method 95% margin."""
    games = wins + draws + losses
    score = (wins + 0.5 * draws) / games
    adjusted = (wins + 0.5 * draws + 0.5) / (games + 1)
    elo = 400 * math.log10(adjusted / (1 - adjusted))
    margin = 1.96 * 400 / math.log(10) / math.sqrt(games * adjusted * (1 - adjusted))
    return score, adjusted, elo, margin


def _write_result(step, wins, draws, losses, candidate_stats, baseline_stats, seconds,
                  game_count=GAME_COUNT, outcome_counts=None, title=None):
    """Append the completed experiment row and calculation details to Markdown."""
    score, adjusted, elo, margin = _summary(wins, draws, losses)
    candidate_moves = candidate_stats["moves"]
    baseline_moves = baseline_stats["moves"]
    avg_candidate_nodes = candidate_stats["nodes"] / candidate_moves if candidate_moves else 0
    avg_base_nodes = baseline_stats["nodes"] / baseline_moves if baseline_moves else 0
    avg_candidate_depth = candidate_stats["depth"] / candidate_moves if candidate_moves else 0
    avg_base_depth = baseline_stats["depth"] / baseline_moves if baseline_moves else 0
    report = Path(__file__).with_name("search_experiment_results.md")
    is_new = not report.exists()
    with report.open("a", encoding="utf-8", newline="\n") as output:
        if is_new:
            output.write(
                "# Search feature experiments\n\n"
                "Seeded openings drawn reproducibly from "
                "100 distinct 6–8 ply lines, each paired with colors swapped. "
                "Book replies are disabled during games. Elo uses a 0.5-game "
                "continuity correction and an approximate 95% delta-method margin.\n\n"
                "| Step | Candidate W/D/L | Score | Elo +/- 95% | Candidate nodes/move | "
                "Candidate depth | Baseline nodes/move | Baseline depth | Seconds |\n"
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
            )
        output.write(
            f"| {title or f'{step}: {STEP_NAMES[step]}'} | {wins}/{draws}/{losses} | {score:.3f} | "
            f"{elo:+.0f} +/- {margin:.0f} | {avg_candidate_nodes:.0f} | {avg_candidate_depth:.2f} | "
            f"{avg_base_nodes:.0f} | {avg_base_depth:.2f} | {seconds:.1f} |\n"
        )
        output.write(
            f"\n{title or f'Step {step}'} calculation: raw score `({wins} + 0.5×{draws}) / {game_count}` "
            f"= `{score:.4f}`; adjusted score `({wins} + 0.5×{draws} + 0.5) / "
            f"({game_count} + 1)` = `{adjusted:.4f}`; Elo `400×log10(S/(1−S))` "
            f"= `{elo:+.2f}`; margin `1.96×400/ln(10)/sqrt(N×S×(1−S))` "
            f"= `{margin:.2f}`.\n\n"
        )
        if outcome_counts:
            output.write(
                "Ending counts: " + ", ".join(
                    f"{name}={outcome_counts.get(name, 0)}" for name in
                    ("checkmate", "stalemate", "draw", "adjudication")
                ) + ".\n\n"
            )
    print(f"Score: {score:.3f}; Elo {elo:+.0f} +/- {margin:.0f}")
    print(f"Candidate nodes/move {avg_candidate_nodes:.0f}, depth {avg_candidate_depth:.2f}")
    print(f"Baseline nodes/move {avg_base_nodes:.0f}, depth {avg_base_depth:.2f}")
    if outcome_counts:
        print("Game endings: " + ", ".join(
            f"{name}={outcome_counts.get(name, 0)}" for name in
            ("checkmate", "stalemate", "draw", "adjudication")
        ))
    print(f"Results appended to {report}")


def run_step(step):
    """Run a paired 200-game A/B experiment for one cumulative feature step."""
    openings = starting_lines()
    candidate_config = CONFIGS[step]
    baseline_config = CONFIGS[step - 1]
    wins = draws = losses = 0
    candidate_stats = {"nodes": 0, "depth": 0, "moves": 0}
    baseline_stats = {"nodes": 0, "depth": 0, "moves": 0}
    started = time.perf_counter()
    completed = 0
    for opening in openings:
        for candidate_color in ("white", "black"):
            winner, stats, _ = play_game(
                opening, candidate_color, candidate_config, baseline_config,
                fixed_depth_baseline=step in (1, 2),
                fixed_depth_candidate=step == 1,
            )
            if winner is None:
                draws += 1
            elif winner == candidate_color:
                wins += 1
            else:
                losses += 1
            for source, totals in (("candidate", candidate_stats), ("baseline", baseline_stats)):
                for key in ("nodes", "depth", "moves"):
                    totals[key] += stats[source][key]
            completed += 1
            if completed % 10 == 0:
                print(f"Step {step}: completed {completed}/{GAME_COUNT}", flush=True)
    _write_result(
        step, wins, draws, losses, candidate_stats, baseline_stats,
        time.perf_counter() - started,
    )


def run_final():
    """Compare all features to the original search at one second per move."""
    openings = starting_lines()
    candidate_config = CONFIGS[-1]
    baseline_config = CONFIGS[0]
    wins = draws = losses = 0
    candidate_stats = {"nodes": 0, "depth": 0, "moves": 0}
    baseline_stats = {"nodes": 0, "depth": 0, "moves": 0}
    endings = Counter()
    started = time.perf_counter()
    completed = 0
    for opening in openings[: FINAL_GAME_COUNT // 2]:
        for candidate_color in ("white", "black"):
            winner, stats, ending = play_game(
                opening, candidate_color, candidate_config, baseline_config,
                time_per_move=FINAL_TIME_PER_MOVE, ply_cap=FINAL_PLY_CAP,
                baseline_depth=2,
            )
            endings[ending] += 1
            if winner is None:
                draws += 1
            elif winner == candidate_color:
                wins += 1
            else:
                losses += 1
            for source, totals in (("candidate", candidate_stats), ("baseline", baseline_stats)):
                for key in ("nodes", "depth", "moves"):
                    totals[key] += stats[source][key]
            completed += 1
            if completed % 10 == 0:
                print(f"Final comparison: completed {completed}/{FINAL_GAME_COUNT}", flush=True)
    _write_result(
        "Final", wins, draws, losses, candidate_stats, baseline_stats,
        time.perf_counter() - started, game_count=FINAL_GAME_COUNT,
        outcome_counts=endings, title="Final all-on vs original all-off (1.0s)",
    )


def main():
    """Parse the requested feature step and run only that experiment."""
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--step", type=int, choices=range(1, 6))
    group.add_argument("--final", action="store_true")
    args = parser.parse_args()
    run_final() if args.final else run_step(args.step)


if __name__ == "__main__":
    main()
