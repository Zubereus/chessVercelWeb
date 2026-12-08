import unittest
import time
from unittest.mock import patch

from api import MAX_MCTS_ITERATIONS, api_response, rebuild_game
from api.opening_book import (
    build_opening_book,
    get_book_move,
    load_opening_book,
    load_opening_lines,
    opening_book,
    position_key,
)

STANDARD_START = {"type": "standard"}


class ChessApiTests(unittest.TestCase):
    def test_health(self):
        status, result = api_response("health")
        self.assertEqual(status, 200)
        self.assertEqual(result, {"status": "ok"})

    def test_new_game_returns_standard_start_and_legal_moves(self):
        status, result = api_response("new-game", {})
        self.assertEqual(status, 200)
        self.assertEqual(result["start_position"], {"type": "standard"})
        self.assertEqual(len(result["legal_moves"]), 20)

    def test_legal_moves_from_standard_start_has_twenty_moves(self):
        status, result = api_response(
            "legal-moves", {"start_position": STANDARD_START, "moves": []}
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(result["legal_moves"]), 20)

    def test_legal_moves_replays_a_move(self):
        status, result = api_response(
            "legal-moves", {
                "start_position": STANDARD_START,
                "moves": [{"from": "e2", "to": "e4"}],
            }
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["moves"], [{"from": "e2", "to": "e4"}])
        self.assertEqual(len(result["legal_moves"]), 20)

    def test_illegal_move_is_rejected(self):
        status, result = api_response(
            "legal-moves", {
                "start_position": STANDARD_START,
                "moves": [{"from": "e2", "to": "e5"}],
            }
        )
        self.assertEqual(status, 400)
        self.assertIn("Illegal move", result["error"])

    def test_alpha_beta_returns_a_move_at_depth_two(self):
        status, result = api_response(
            "ai-move", {
                "start_position": STANDARD_START,
                "moves": [],
                "algorithm": "alphabeta",
                "depth": 2,
                "book_max_plies": 0,
            }
        )
        self.assertEqual(status, 200)
        self.assertRegex(result["move"]["from"], r"^[a-h][1-8]$")
        self.assertEqual(result["depth_completed"], 2)
        self.assertGreater(result["node_count"], 0)

    def test_mcts_returns_a_move_at_depth_two_equivalent_work(self):
        status, result = api_response(
            "ai-move", {
                "start_position": STANDARD_START,
                "moves": [],
                "algorithm": "mcts",
                "mcts_iterations": 2,
                "book_max_plies": 0,
            }
        )
        self.assertEqual(status, 200)
        self.assertRegex(result["move"]["from"], r"^[a-h][1-8]$")
        self.assertEqual(result["iteration_count"], 2)

    def test_mcts_accepts_maximum_iterations_and_rejects_more(self):
        base_request = {
            "start_position": STANDARD_START,
            "moves": [],
            "algorithm": "mcts",
            "book_max_plies": 0,
        }
        status, result = api_response(
            "ai-move", {**base_request, "mcts_iterations": MAX_MCTS_ITERATIONS}
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["iteration_count"], MAX_MCTS_ITERATIONS)

        status, error = api_response(
            "ai-move", {**base_request, "mcts_iterations": MAX_MCTS_ITERATIONS + 1}
        )
        self.assertEqual(status, 400)
        self.assertIn("mcts_iterations", error["error"])

    def test_full_lichess_dataset_is_bundled(self):
        lines = load_opening_lines()
        self.assertEqual(len(lines), 3865)
        book = opening_book()
        self.assertEqual(len(book), 5579)
        self.assertEqual(
            sum(sum(move_weights.values()) for move_weights in book.values()),
            sum(len(line) for _, line in lines),
        )

    def test_precomputed_json_matches_a_fresh_tsv_build(self):
        self.assertEqual(load_opening_book(), build_opening_book())

    def test_precomputed_json_loads_in_under_half_a_second(self):
        started = time.perf_counter()
        book = load_opening_book()
        elapsed = time.perf_counter() - started
        self.assertTrue(book)
        self.assertLess(elapsed, 0.5)

    def test_book_key_uses_fen_position_fields_without_move_counters(self):
        board, _ = rebuild_game(STANDARD_START, [])
        self.assertEqual(
            position_key(board),
            "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -",
        )
        board, _ = rebuild_game(STANDARD_START, [{"from": "e2", "to": "e4"}])
        self.assertTrue(position_key(board).endswith(" b KQkq -"))
        board, _ = rebuild_game(STANDARD_START, [
            {"from": "e2", "to": "e4"}, {"from": "a7", "to": "a6"},
            {"from": "e4", "to": "e5"}, {"from": "d7", "to": "d5"},
        ])
        self.assertTrue(position_key(board).endswith(" w KQkq d6"))

    def test_book_merges_transposed_positions_and_counts_both_lines(self):
        first, _ = rebuild_game(STANDARD_START, [
            {"from": "d2", "to": "d4"}, {"from": "d7", "to": "d5"},
            {"from": "c2", "to": "c4"}, {"from": "e7", "to": "e6"},
            {"from": "b1", "to": "c3"}, {"from": "g8", "to": "f6"},
        ])
        second, _ = rebuild_game(STANDARD_START, [
            {"from": "d2", "to": "d4"}, {"from": "g8", "to": "f6"},
            {"from": "c2", "to": "c4"}, {"from": "e7", "to": "e6"},
            {"from": "b1", "to": "c3"}, {"from": "d7", "to": "d5"},
        ])
        key = position_key(first)
        self.assertEqual(key, position_key(second))
        self.assertGreaterEqual(opening_book()[key]["c1g5"], 2)

    def test_get_book_move_is_seedable_and_returns_a_legal_move(self):
        board, _ = rebuild_game(STANDARD_START, [])
        first = get_book_move(board, seed=77)
        second = get_book_move(board, seed=77)
        self.assertEqual(first.getId(), second.getId())
        self.assertIn(first.getId(), [move.getId() for move in board.getAllLegalMove(board.turn)])

    @patch("api.AIThinkTank")
    def test_ai_returns_direct_book_move_without_search_statistics(self, ai_class):
        request = {
            "start_position": STANDARD_START,
            "moves": [],
            "algorithm": "alphabeta",
            "depth": 1,
        }
        status, result = api_response("ai-move", request)
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "book")
        self.assertIn("evaluation", result)
        self.assertNotIn("node_count", result)
        self.assertNotIn("depth_completed", result)
        self.assertNotIn("time_seconds", result)
        ai_class.assert_not_called()

    def test_book_limit_falls_back_to_normal_search(self):
        request = {
            "start_position": STANDARD_START,
            "moves": [],
            "algorithm": "alphabeta",
            "depth": 1,
            "book_max_plies": 0,
        }
        status, result = api_response("ai-move", request)
        self.assertEqual(status, 200)
        self.assertEqual(result["source"], "search")
        self.assertGreater(result["node_count"], 0)

    def test_book_limit_must_be_in_range(self):
        status, result = api_response(
            "ai-move", {
                "start_position": STANDARD_START,
                "moves": [],
                "algorithm": "alphabeta",
                "depth": 1,
                "book_max_plies": -1,
            }
        )
        self.assertEqual(status, 400)
        self.assertIn("book_max_plies", result["error"])


if __name__ == "__main__":
    unittest.main()
