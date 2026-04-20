#!/usr/bin/env python3
"""Unit tests for tictactoe.1s.py"""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

# Load the plugin module without executing __main__
_PLUGIN_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "Games", "tictactoe.1s.py")
)
spec = importlib.util.spec_from_file_location("tictactoe", _PLUGIN_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class _TmpStateFile:
    """Mixin: redirect mod.STATE_FILE to a fresh temp file for each test."""

    def setUp(self):
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self._orig_state_file = mod.STATE_FILE
        mod.STATE_FILE = self._tmp_path

    def tearDown(self):
        mod.STATE_FILE = self._orig_state_file
        if os.path.exists(self._tmp_path):
            os.unlink(self._tmp_path)


# ---------------------------------------------------------------------------
# check_winner
# ---------------------------------------------------------------------------

class TestCheckWinner(unittest.TestCase):
    def test_no_winner_empty_board(self):
        self.assertIsNone(mod.check_winner([" "] * 9))

    def test_x_wins_top_row(self):
        self.assertEqual(mod.check_winner(["X", "X", "X", " ", " ", " ", " ", " ", " "]), "X")

    def test_o_wins_middle_row(self):
        self.assertEqual(mod.check_winner([" ", " ", " ", "O", "O", "O", " ", " ", " "]), "O")

    def test_x_wins_bottom_row(self):
        self.assertEqual(mod.check_winner([" ", " ", " ", " ", " ", " ", "X", "X", "X"]), "X")

    def test_x_wins_left_col(self):
        self.assertEqual(mod.check_winner(["X", " ", " ", "X", " ", " ", "X", " ", " "]), "X")

    def test_o_wins_middle_col(self):
        self.assertEqual(mod.check_winner([" ", "O", " ", " ", "O", " ", " ", "O", " "]), "O")

    def test_x_wins_right_col(self):
        self.assertEqual(mod.check_winner([" ", " ", "X", " ", " ", "X", " ", " ", "X"]), "X")

    def test_x_wins_main_diagonal(self):
        self.assertEqual(mod.check_winner(["X", " ", " ", " ", "X", " ", " ", " ", "X"]), "X")

    def test_o_wins_anti_diagonal(self):
        self.assertEqual(mod.check_winner([" ", " ", "O", " ", "O", " ", "O", " ", " "]), "O")

    def test_draw(self):
        # X O X / O X O / O X O — no winner, board full
        self.assertEqual(mod.check_winner(["X", "O", "X", "O", "X", "O", "O", "X", "O"]), "draw")

    def test_no_winner_partial_board(self):
        self.assertIsNone(mod.check_winner(["X", "O", " ", " ", "X", " ", " ", " ", " "]))


# ---------------------------------------------------------------------------
# default_state / _is_valid_state
# ---------------------------------------------------------------------------

class TestDefaultState(unittest.TestCase):
    def test_structure(self):
        s = mod.default_state()
        self.assertEqual(s["board"], [" "] * 9)
        self.assertEqual(s["turn"], "X")
        self.assertIsNone(s["winner"])
        self.assertTrue(s["active"])

    def test_is_valid(self):
        self.assertTrue(mod._is_valid_state(mod.default_state()))

    def test_invalid_missing_key(self):
        s = mod.default_state()
        del s["board"]
        self.assertFalse(mod._is_valid_state(s))

    def test_invalid_wrong_board_length(self):
        s = mod.default_state()
        s["board"] = [" "] * 8
        self.assertFalse(mod._is_valid_state(s))

    def test_invalid_not_dict(self):
        self.assertFalse(mod._is_valid_state("garbage"))


# ---------------------------------------------------------------------------
# State I/O
# ---------------------------------------------------------------------------

class TestStateIO(_TmpStateFile, unittest.TestCase):
    def test_save_and_load(self):
        state = mod.default_state()
        state["turn"] = "O"
        mod.save_state(state)
        loaded = mod.load_state()
        self.assertEqual(loaded["turn"], "O")

    def test_load_missing_file_returns_default(self):
        os.unlink(self._tmp_path)
        loaded = mod.load_state()
        self.assertEqual(loaded, mod.default_state())

    def test_load_corrupt_file_returns_default(self):
        with open(self._tmp_path, "w") as f:
            f.write("not json{{")
        loaded = mod.load_state()
        self.assertEqual(loaded, mod.default_state())

    def test_load_invalid_shape_returns_default(self):
        with open(self._tmp_path, "w") as f:
            json.dump({"foo": "bar"}, f)
        loaded = mod.load_state()
        self.assertEqual(loaded, mod.default_state())

    def test_save_is_atomic(self):
        """save_state should produce a valid JSON file (not partial)."""
        mod.save_state(mod.default_state())
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertTrue(mod._is_valid_state(data))


# ---------------------------------------------------------------------------
# cmd_move
# ---------------------------------------------------------------------------

class TestCmdMove(_TmpStateFile, unittest.TestCase):
    def setUp(self):
        super().setUp()
        mod.save_state(mod.default_state())

    def test_valid_move_places_mark(self):
        mod.cmd_move(4)
        state = mod.load_state()
        self.assertEqual(state["board"][4], "X")
        self.assertEqual(state["turn"], "O")

    def test_move_on_occupied_cell_ignored(self):
        mod.cmd_move(4)
        mod.cmd_move(4)  # O tries to take X's cell
        state = mod.load_state()
        self.assertEqual(state["board"][4], "X")
        self.assertEqual(state["turn"], "O")  # still O's turn

    def test_move_out_of_range_ignored(self):
        mod.cmd_move(9)
        state = mod.load_state()
        self.assertEqual(state["board"], [" "] * 9)

    def test_move_negative_index_ignored(self):
        mod.cmd_move(-1)
        state = mod.load_state()
        self.assertEqual(state["board"], [" "] * 9)

    def test_winning_move_sets_winner(self):
        # X takes 0,1,2 (top row wins)
        mod.cmd_move(0)  # X
        mod.cmd_move(3)  # O
        mod.cmd_move(1)  # X
        mod.cmd_move(4)  # O
        mod.cmd_move(2)  # X wins
        state = mod.load_state()
        self.assertEqual(state["winner"], "X")

    def test_move_after_win_ignored(self):
        mod.cmd_move(0)  # X
        mod.cmd_move(3)  # O
        mod.cmd_move(1)  # X
        mod.cmd_move(4)  # O
        mod.cmd_move(2)  # X wins
        mod.cmd_move(5)  # should be ignored
        state = mod.load_state()
        self.assertEqual(state["board"][5], " ")

    def test_draw_detection(self):
        # Force a draw: moves alternate X/O
        moves = [4, 0, 2, 6, 3, 5, 1, 7, 8]
        for m in moves:
            mod.cmd_move(m)
        state = mod.load_state()
        self.assertEqual(state["winner"], "draw")

    def test_move_on_aborted_game_ignored(self):
        mod.cmd_abort()
        mod.cmd_move(0)
        state = mod.load_state()
        self.assertEqual(state["board"][0], " ")


# ---------------------------------------------------------------------------
# cmd_new
# ---------------------------------------------------------------------------

class TestCmdNew(_TmpStateFile, unittest.TestCase):
    def test_new_game_resets_state(self):
        state = mod.default_state()
        state["board"][0] = "X"
        state["turn"] = "O"
        state["winner"] = "X"
        state["active"] = False
        mod.save_state(state)

        mod.cmd_new()
        loaded = mod.load_state()
        self.assertEqual(loaded, mod.default_state())

    def test_new_game_after_abort_reactivates(self):
        mod.save_state(mod.default_state())
        mod.cmd_abort()
        mod.cmd_new()
        state = mod.load_state()
        self.assertTrue(state["active"])
        self.assertIsNone(state["winner"])


# ---------------------------------------------------------------------------
# cmd_abort
# ---------------------------------------------------------------------------

class TestCmdAbort(_TmpStateFile, unittest.TestCase):
    def setUp(self):
        super().setUp()
        mod.save_state(mod.default_state())

    def test_abort_sets_inactive(self):
        mod.cmd_abort()
        state = mod.load_state()
        self.assertFalse(state["active"])

    def test_abort_preserves_board(self):
        mod.cmd_move(0)
        mod.cmd_abort()
        state = mod.load_state()
        self.assertEqual(state["board"][0], "X")
        self.assertFalse(state["active"])

    def test_abort_mid_game_does_not_set_winner(self):
        mod.cmd_move(0)
        mod.cmd_abort()
        state = mod.load_state()
        self.assertIsNone(state["winner"])


# ---------------------------------------------------------------------------
# render() output
# ---------------------------------------------------------------------------

class TestRenderOutput(_TmpStateFile, unittest.TestCase):
    def setUp(self):
        super().setUp()
        mod.save_state(mod.default_state())

    def _capture_render(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            mod.render()
        return buf.getvalue()

    def test_render_new_game_contains_turn_indicator(self):
        output = self._capture_render()
        self.assertIn("X's turn", output)

    def test_render_contains_separator(self):
        output = self._capture_render()
        self.assertIn("---", output)

    def test_render_contains_abort_button(self):
        output = self._capture_render()
        self.assertIn("Abort Game", output)

    def test_render_contains_new_game_button(self):
        output = self._capture_render()
        self.assertIn("New Game", output)

    def test_render_aborted_game_no_abort_button(self):
        mod.cmd_abort()
        output = self._capture_render()
        self.assertNotIn("Abort Game", output)
        self.assertIn("New Game", output)

    def test_render_winner_shows_winner(self):
        mod.cmd_move(0)  # X
        mod.cmd_move(3)  # O
        mod.cmd_move(1)  # X
        mod.cmd_move(4)  # O
        mod.cmd_move(2)  # X wins
        output = self._capture_render()
        self.assertIn("X wins", output)
        self.assertNotIn("Abort Game", output)

    def test_render_draw_shows_draw(self):
        moves = [4, 0, 2, 6, 3, 5, 1, 7, 8]
        for m in moves:
            mod.cmd_move(m)
        output = self._capture_render()
        self.assertIn("draw", output.lower())

    def test_render_visual_rows_have_no_pipe_in_label(self):
        """Visual row lines (font=Menlo size=16) must not have | in their label part."""
        output = self._capture_render()
        for line in output.splitlines():
            if "font=Menlo size=16" in line:
                # Everything before the first ' | ' is the label
                label = line.split(" | ")[0]
                self.assertNotIn("|", label, f"Pipe found in visual row label: {line!r}")


# ---------------------------------------------------------------------------
# CLI dispatch (subprocess) tests
# ---------------------------------------------------------------------------

class TestCLIDispatch(unittest.TestCase):
    """Shell out to the plugin to verify the __main__ dispatch works end-to-end."""

    def setUp(self):
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.unlink(self._tmp_path)  # let the plugin create it on first write

    def tearDown(self):
        if os.path.exists(self._tmp_path):
            os.unlink(self._tmp_path)

    def _run(self, *args):
        """Run the plugin script with TICTACTOE_STATE_FILE pointing to the temp file."""
        return subprocess.run(
            [sys.executable, _PLUGIN_PATH] + list(args),
            capture_output=True,
            text=True,
            env={**os.environ, "TICTACTOE_STATE_FILE": self._tmp_path},
        )

    def test_new_creates_valid_state_file(self):
        result = self._run("new")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(os.path.exists(self._tmp_path))
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertEqual(data["board"], [" "] * 9)
        self.assertTrue(data["active"])

    def test_move_updates_state_file(self):
        self._run("new")
        result = self._run("move", "4")
        self.assertEqual(result.returncode, 0)
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertEqual(data["board"][4], "X")

    def test_abort_sets_inactive_in_state_file(self):
        self._run("new")
        result = self._run("abort")
        self.assertEqual(result.returncode, 0)
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertFalse(data["active"])

    def test_render_no_args_exits_zero_and_outputs_title(self):
        self._run("new")
        result = self._run()
        self.assertEqual(result.returncode, 0)
        self.assertIn("TTT:", result.stdout)

    def test_invalid_move_arg_exits_zero(self):
        self._run("new")
        result = self._run("move", "notanumber")
        self.assertEqual(result.returncode, 0)  # should not crash

    def test_unknown_arg_falls_through_to_render(self):
        self._run("new")
        result = self._run("unknown_command")
        self.assertEqual(result.returncode, 0)
        self.assertIn("TTT:", result.stdout)


if __name__ == "__main__":
    unittest.main()
