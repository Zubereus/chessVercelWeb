"""Run a paired 100-game book-versus-search experiment through the API handlers."""

import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import api_response, game_status, rebuild_game
from api.opening_book import load_opening_lines, opening_book, position_key
from src.chess_replicated.enum_chess import PieceType, Team


GAME_COUNT = 100
PAIRS = GAME_COUNT // 2
DEPTH = 1
PLY_CAP = 80
MATERIAL_VALUES = {
    PieceType.PAWN: 100,
    PieceType.KNIGHT: 320,
    PieceType.BISHOP: 330,
    PieceType.ROOK: 500,
    PieceType.QUEEN: 900,
    PieceType.KING: 0,
}


def move_request(uci):
    """Convert a UCI coordinate move into the stateless API move shape."""
    move = {"from": uci[:2], "to": uci[2:4]}
    if len(uci) == 5:
        move["promotion"] = uci[4].upper()
    return move


def starting_lines():
    """Choose distinct legal six-to-eight-ply lines with a book continuation."""
    book = opening_book()
    candidates = list({
        tuple(line) for _, line in load_opening_lines() if 6 <= len(line) <= 8
    })
    random.Random(20261209).shuffle(candidates)
    selected = []
    for line in candidates:
        moves = [move_request(uci) for uci in line]
        try:
            board, counts = rebuild_game({"type": "standard"}, moves)
        except ValueError:
            continue
        if position_key(board) not in book:
            continue
        if game_status(board, counts)["status"] in ("checkmate", "stalemate", "draw"):
            continue
        selected.append((line, moves))
        if len(selected) == PAIRS:
            return selected
    raise RuntimeError(f"Only found {len(selected)} valid starting lines; need {PAIRS}.")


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


def adjudicate_cap(moves):
    """Adjudicate an 80-ply game as a draw within one pawn, else material win."""
    board, _ = rebuild_game({"type": "standard"}, moves)
    advantage = material_balance(board)
    if abs(advantage) <= MATERIAL_VALUES[PieceType.PAWN]:
        return None
    return "white" if advantage > 0 else "black"


def play_game(opening_moves, book_color):
    """Play one stateless API game and return its result and book move count."""
    moves = list(opening_moves)
    book_move_count = 0
    while len(moves) < PLY_CAP:
        moving_color = "white" if len(moves) % 2 == 0 else "black"
        use_book = moving_color == book_color
        status, result = api_response("ai-move", {
            "start_position": {"type": "standard"},
            "moves": moves,
            "algorithm": "alphabeta",
            "depth": DEPTH,
            "book_max_plies": 16 if use_book else 0,
        })
        if status != 200:
            raise RuntimeError(result.get("error", "API handler failed."))
        moves = result["moves"]
        book_move_count += result["source"] == "book"
        game_state = result["game"]["status"]
        if game_state in ("draw", "stalemate"):
            return None, book_move_count
        if game_state == "checkmate":
            return moving_color, book_move_count
    return adjudicate_cap(moves), book_move_count


def elo_estimate(wins, draws, losses):
    """Compute a rough logistic Elo estimate and approximate 95% margin."""
    games = wins + draws + losses
    score = (wins + draws / 2 + 0.5) / (games + 1)
    rating = 400 * math.log10(score / (1 - score))
    margin = 1.96 * 400 / math.log(10) / (games * score * (1 - score)) ** 0.5
    return rating, margin


def main():
    """Run 50 opening pairs, swapping the book player's color in each pair."""
    openings = starting_lines()
    wins = draws = losses = total_book_moves = 0
    started = time.perf_counter()
    for pair_number, (line, opening_moves) in enumerate(openings, start=1):
        for game_number, book_color in enumerate(("white", "black")):
            winner, book_moves = play_game(opening_moves, book_color)
            total_book_moves += book_moves
            if winner is None:
                draws += 1
            elif winner == book_color:
                wins += 1
            else:
                losses += 1
            completed = (pair_number - 1) * 2 + game_number + 1
            if completed % 10 == 0:
                print(f"Completed {completed}/{GAME_COUNT} games", flush=True)

    rating, margin = elo_estimate(wins, draws, losses)
    elapsed = time.perf_counter() - started
    print(f"Games: {GAME_COUNT}; depth: {DEPTH}; cap: {PLY_CAP} plies")
    print(f"Book W/D/L: {wins}/{draws}/{losses}")
    print(f"Book moves played: {total_book_moves}")
    print(f"Rough Elo difference: {rating:+.0f} +/- {margin:.0f} (approx. 95% margin)")
    print(f"Elapsed: {elapsed:.1f} seconds")


if __name__ == "__main__":
    main()
