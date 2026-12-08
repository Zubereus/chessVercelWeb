"""Small CC0 opening book keyed by the chess position, not its move history."""

import csv
import json
import random
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from src.chess_replicated.chess_board import Board
from src.chess_replicated.enum_chess import MoveType, PieceType, Team


BOOK_MAX_PLIES = 16  # Default API book limit; callers can request a smaller or larger limit.
BOOK_JSON_PATH = Path(__file__).with_name("opening_book.json")
BOOK_TSV_PATH = Path(__file__).with_name("openings.tsv")
_PIECE_LETTERS = {
    PieceType.PAWN: "p",
    PieceType.KNIGHT: "n",
    PieceType.BISHOP: "b",
    PieceType.ROOK: "r",
    PieceType.QUEEN: "q",
    PieceType.KING: "k",
}


def load_opening_lines(data_path=BOOK_TSV_PATH):
    """Read the bundled UCI export for the offline book builder and experiments."""
    with data_path.open(encoding="utf-8", newline="") as data_file:
        return tuple(
            (row["name"], tuple(row["uci"].split()))
            for row in csv.DictReader(data_file, delimiter="\t")
        )


def position_key(board):
    """Return the first four FEN fields, omitting move counters."""
    ranks = []
    for row in range(8):
        empty_count = 0
        rank = ""
        for column in range(8):
            piece = board.getSquare(row * 8 + column).getPiece()
            if piece is None:
                empty_count += 1
                continue
            if empty_count:
                rank += str(empty_count)
                empty_count = 0
            letter = _PIECE_LETTERS[piece.getPieceType()]
            rank += letter.upper() if piece.getTeam() == Team.WHITE else letter
        if empty_count:
            rank += str(empty_count)
        ranks.append(rank)

    turn = "w" if board.turn == Team.WHITE else "b"
    rights = "".join(
        symbol for symbol, king_square, rook_square, team in (
            ("K", 60, 63, Team.WHITE), ("Q", 60, 56, Team.WHITE),
            ("k", 4, 7, Team.BLACK), ("q", 4, 0, Team.BLACK),
        )
        if _has_castling_right(board, king_square, rook_square, team)
    ) or "-"
    en_passant = _en_passant_square(board)
    return f"{'/'.join(ranks)} {turn} {rights} {en_passant}"


def _has_castling_right(board, king_square, rook_square, team):
    """Check the engine's first-move flags for one castling side."""
    king = board.getSquare(king_square).getPiece()
    rook = board.getSquare(rook_square).getPiece()
    return (
        king is not None and king.getPieceType() == PieceType.KING
        and king.getTeam() == team and king.isFirstMove()
        and rook is not None and rook.getPieceType() == PieceType.ROOK
        and rook.getTeam() == team and rook.isFirstMove()
    )


def _en_passant_square(board):
    """Return the FEN target square created by the most recent pawn double-step."""
    last_move = board.peekLastMove()
    if last_move is None or last_move.getType() != MoveType.PAWN_JUMP:
        return "-"
    if not any(move.getType() == MoveType.ENPASSENT for move in board.getAllLegalMove(board.turn)):
        return "-"
    target = (last_move.getStartPos() + last_move.getEndPos()) // 2
    return _index_to_square(target)


def _index_to_square(index):
    """Convert the engine's board index into algebraic notation."""
    return "abcdefgh"[index % 8] + str(8 - index // 8)


def _uci_move(board, uci):
    """Find a legal engine move matching a bundled UCI move, if present."""
    return _find_uci_move(board.getAllLegalMove(board.turn), uci)


def _find_uci_move(legal_moves, uci):
    """Match one UCI string against a previously generated legal move list."""
    if len(uci) not in (4, 5):
        return None
    start = _square_to_index(uci[:2])
    end = _square_to_index(uci[2:4])
    promotion = uci[4].upper() if len(uci) == 5 else None
    return next((
        move for move in legal_moves
        if move.getStartPos() == start and move.getEndPos() == end
        and move.getPromotion() == promotion
    ), None)


def _square_to_index(square):
    """Convert a valid bundled algebraic square into the engine index."""
    return (8 - int(square[1])) * 8 + "abcdefgh".index(square[0])


def build_opening_book(opening_lines=None):
    """Build weighted position entries from opening lines, for offline generation."""
    opening_lines = load_opening_lines() if opening_lines is None else opening_lines
    root = {"moves": {}}
    for _, line in opening_lines:
        node = root
        for uci in line:
            child = node["moves"].setdefault(uci, {"weight": 0, "moves": {}})
            child["weight"] += 1
            node = child

    weights = defaultdict(lambda: defaultdict(int))

    def walk_trie(node, board):
        """Visit each shared line prefix once and add its line frequency."""
        if not node["moves"]:
            return
        legal_moves = board.getAllLegalMove(board.turn)
        key = position_key(board)
        for uci, child in node["moves"].items():
            move = _find_uci_move(legal_moves, uci)
            if move is None:
                continue
            weights[key][uci] += child["weight"]
            board.makeMove(move)
            walk_trie(child, board)
            board.undoMove()

    walk_trie(root, Board())
    return {key: dict(moves) for key, moves in weights.items()}


def load_opening_book(data_path=BOOK_JSON_PATH):
    """Load the compact precomputed book JSON from disk."""
    with data_path.open(encoding="utf-8") as book_file:
        return json.load(book_file)


@lru_cache(maxsize=1)
def opening_book():
    """Load and cache the bundled JSON without rebuilding from source lines."""
    return load_opening_book()


def get_book_move(board, rng=None, seed=None):
    """Choose a weighted legal book continuation, returning None when absent."""
    if rng is not None and seed is not None:
        raise ValueError("Pass either rng or seed, not both.")
    chooser = rng if rng is not None else random.Random(seed)
    legal_moves = board.getAllLegalMove(board.turn)
    legal_by_uci = {}
    for move in legal_moves:
        promotion = move.getPromotion()
        suffix = promotion.lower() if promotion else ""
        uci = f"{_index_to_square(move.getStartPos())}{_index_to_square(move.getEndPos())}{suffix}"
        legal_by_uci[uci] = move

    remaining = {
        uci: weight for uci, weight in opening_book().get(position_key(board), {}).items()
        if uci in legal_by_uci and weight > 0
    }
    while remaining:
        total = sum(remaining.values())
        choice = chooser.randrange(total)
        for uci, weight in remaining.items():
            if choice < weight:
                return legal_by_uci[uci]
            choice -= weight
        remaining.pop(uci)
    return None
