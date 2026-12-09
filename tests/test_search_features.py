"""Correctness checks for the optional Alpha-Beta search features."""

import unittest
from collections import Counter
from copy import deepcopy

from api import build_starting_board, game_status, rebuild_game
from src.chess_replicated.alphabeta_fast import (
    ALL_FEATURES,
    FastNegaMax,
    SearchConfig,
    SearchTimeout,
)
from src.chess_replicated.hashentry import EntryType, HashEntry
from api.opening_book import load_opening_lines, position_key


def _move_data(uci):
    """Convert one bundled UCI move to the API replay representation."""
    move = {"from": uci[:2], "to": uci[2:4]}
    if len(uci) == 5:
        move["promotion"] = uci[4].upper()
    return move


def _twenty_opening_positions():
    """Return 20 distinct replayed positions from the full bundled dataset."""
    positions = []
    seen = set()
    for _, line in load_opening_lines():
        if not 6 <= len(line) <= 8:
            continue
        try:
            board, _ = rebuild_game(
                {"type": "standard"}, [_move_data(uci) for uci in line]
            )
        except ValueError:
            continue
        key = position_key(board)
        if key not in seen:
            positions.append(board)
            seen.add(key)
        if len(positions) == 20:
            return positions
    raise AssertionError(f"Only found {len(positions)} unique test positions.")


class SearchFeatureTests(unittest.TestCase):
    def test_mvv_lva_keeps_scores_and_reduces_nodes_on_twenty_positions(self):
        baseline_config = SearchConfig(
            use_mvv_lva=False,
            use_iterative_deepening=False,
            use_quiescence=False,
            use_tt=False,
            use_killers=False,
        )
        candidate_config = SearchConfig(
            use_mvv_lva=True,
            use_iterative_deepening=False,
            use_quiescence=False,
            use_tt=False,
            use_killers=False,
        )
        features = ALL_FEATURES - {"qsearch", "killers"}
        baseline_nodes = 0
        candidate_nodes = 0

        for position in _twenty_opening_positions():
            baseline = FastNegaMax(
                deepcopy(position), features=features, search_config=baseline_config
            )
            candidate = FastNegaMax(
                deepcopy(position), features=features, search_config=candidate_config
            )
            baseline_move, baseline_score, baseline_depth = baseline.search(2)
            candidate_move, candidate_score, candidate_depth = candidate.search(2)
            self.assertIsNotNone(baseline_move)
            self.assertIsNotNone(candidate_move)
            self.assertEqual(baseline_depth, 2)
            self.assertEqual(candidate_depth, 2)
            self.assertEqual(candidate_score, baseline_score)
            baseline_nodes += baseline.node_count
            candidate_nodes += candidate.node_count

        self.assertLess(candidate_nodes, baseline_nodes)

    def test_mate_in_one_is_found_and_move_is_legal(self):
        board = _kqk_position("f6", "g6", "h8")
        engine = FastNegaMax(board, search_config=SearchConfig(
            True, False, False, False, False
        ))
        move, score, _ = engine.search(2)
        self.assertIsNotNone(move)
        self.assertGreater(score, 99000)
        self.assertIn(move.getId(), [candidate.getId() for candidate in board.getAllLegalMove(board.turn)])

    def test_mate_in_two_is_found_and_move_is_legal(self):
        board = _kqk_position("c1", "h7", "a2")
        engine = FastNegaMax(board, search_config=SearchConfig(
            True, False, False, False, False
        ))
        move, score, _ = engine.search(4)
        self.assertIsNotNone(move)
        self.assertGreater(score, 99000)
        self.assertIn(move.getId(), [candidate.getId() for candidate in board.getAllLegalMove(board.turn)])

    def test_checkmate_and_stalemate_are_classified(self):
        checkmate = _kqk_position("f6", "g7", "h8", turn="black")
        stalemate = _kqk_position("f6", "g6", "h8", turn="black")
        self.assertEqual(game_status(checkmate, Counter())["status"], "checkmate")
        self.assertEqual(game_status(stalemate, Counter())["status"], "stalemate")

    def test_iterative_deepening_keeps_last_finished_depth_and_reorders_root(self):
        class StopAtThirdDepth(FastNegaMax):
            """Force a timeout after two completed iterations for a stable check."""

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.first_moves = []
                self.completed_moves = {}

            def _search_root(self, root_moves, depth):
                self.first_moves.append(root_moves[0].getId())
                if depth == 3:
                    raise SearchTimeout
                result = super()._search_root(root_moves, depth)
                self.completed_moves[depth] = result[0].getId()
                return result

        board, _ = rebuild_game({"type": "standard"}, [])
        config = SearchConfig(False, True, False, False, False)
        engine = StopAtThirdDepth(board, search_config=config)
        move, _, completed_depth = engine.search(5)
        self.assertEqual(completed_depth, 2)
        self.assertEqual(move.getId(), engine.completed_moves[2])
        self.assertEqual(engine.first_moves[1], engine.completed_moves[1])

    def test_quiescence_flag_controls_horizon_capture_search(self):
        class QuiescenceSpy(FastNegaMax):
            """Count whether horizon nodes enter capture search."""

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.qsearch_calls = 0

            def _quiesce(self, ply, alpha, beta, qdepth):
                self.qsearch_calls += 1
                return super()._quiesce(ply, alpha, beta, qdepth)

        board, _ = rebuild_game({"type": "standard"}, [])
        with_qsearch = QuiescenceSpy(
            deepcopy(board), search_config=SearchConfig(False, False, True, False, False)
        )
        without_qsearch = QuiescenceSpy(
            deepcopy(board), search_config=SearchConfig(False, False, False, False, False)
        )
        with_qsearch.search(1)
        without_qsearch.search(1)

        self.assertGreater(with_qsearch.qsearch_calls, 0)
        self.assertEqual(without_qsearch.qsearch_calls, 0)

    def test_transposition_table_keeps_deeper_entry_and_remembers_best_move(self):
        board, _ = rebuild_game({"type": "standard"}, [])
        child = deepcopy(board)
        child.makeMove(child.getAllLegalMove(child.turn)[0])
        child_key = child.getHash()
        deeper_entry = HashEntry(37, 9, EntryType.EXACT)
        table = {child_key: deeper_entry}
        best_moves = {}
        engine = FastNegaMax(
            board,
            transposition_table=table,
            best_moves=best_moves,
            features=ALL_FEATURES - {"qsearch", "killers"},
            search_config=SearchConfig(False, False, False, True, False),
        )

        move, _, _ = engine.search(2)

        self.assertIsNotNone(move)
        self.assertIs(table[child_key], deeper_entry)
        self.assertEqual(best_moves[board.getHash()], move.getId())

    def test_killer_ordering_keeps_scores_and_reduces_nodes_on_twenty_positions(self):
        without_killers = SearchConfig(True, False, False, False, False)
        with_killers = SearchConfig(True, False, False, False, True)
        features = ALL_FEATURES - {"qsearch"}
        baseline_nodes = 0
        candidate_nodes = 0

        for position in _twenty_opening_positions():
            baseline = FastNegaMax(
                deepcopy(position), features=features, search_config=without_killers
            )
            candidate = FastNegaMax(
                deepcopy(position), features=features, search_config=with_killers
            )
            baseline_move, baseline_score, _ = baseline.search(2)
            candidate_move, candidate_score, _ = candidate.search(2)
            self.assertIsNotNone(baseline_move)
            self.assertIsNotNone(candidate_move)
            self.assertEqual(candidate_score, baseline_score)
            candidate_nodes += candidate.node_count
            baseline_nodes += baseline.node_count

        self.assertLess(candidate_nodes, baseline_nodes)

    def test_killer_slots_are_used_only_when_enabled(self):
        board, _ = rebuild_game({"type": "standard"}, [])
        moves = board.getAllLegalMove(board.turn)
        chosen_killers = [moves[-1].getId(), moves[-2].getId()]
        enabled = FastNegaMax(board, search_config=SearchConfig(False, False, False, False, True))
        disabled = FastNegaMax(board, search_config=SearchConfig(False, False, False, False, False))
        enabled.killers[0] = chosen_killers

        enabled_order = enabled._ordered(moves, 0, None)
        disabled_order = disabled._ordered(moves, 0, None)

        self.assertEqual(enabled_order[:2], [moves[-1], moves[-2]])
        self.assertNotEqual(disabled_order[:2], [moves[-1], moves[-2]])


def _kqk_position(white_king, white_queen, black_king, turn="white"):
    """Build a small king-and-queen position for forced-mate regression checks."""
    return build_starting_board({
        "type": "custom",
        "turn": turn,
        "pieces": [
            {"type": "king", "color": "white", "square": white_king, "first_move": False},
            {"type": "queen", "color": "white", "square": white_queen, "first_move": False},
            {"type": "king", "color": "black", "square": black_king, "first_move": False},
        ],
    })


if __name__ == "__main__":
    unittest.main()
