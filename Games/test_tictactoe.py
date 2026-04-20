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
from unittest import mock

# Load the plugin module without executing __main__.
# The plugin filename contains a dot (`tictactoe.1s.py`, where `.1s` is the
# BitBar/SwiftBar refresh-interval convention), so a normal `import` statement
# can't be used. We load it explicitly via importlib.
_PLUGIN_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "Games", "tictactoe.1s.py")
)
spec = importlib.util.spec_from_file_location("tictactoe", _PLUGIN_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _play_x_wins_top_row():
    """Play a 5-move sequence where X wins the top row."""
    for m in [0, 3, 1, 4, 2]:
        mod.cmd_move(m)


# Move sequence that fills the board without either side winning.
_DRAW_MOVES = [4, 0, 2, 6, 3, 5, 1, 7, 8]


def _play_draw():
    for m in _DRAW_MOVES:
        mod.cmd_move(m)


class _TmpStateFile:
    """Mixin: redirect mod.STATE_FILE to a fresh temp file for each test."""

    def setUp(self):
        super().setUp()
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        self._orig_state_file = mod.STATE_FILE
        mod.STATE_FILE = self._tmp_path

    def tearDown(self):
        mod.STATE_FILE = self._orig_state_file
        if os.path.exists(self._tmp_path):
            os.unlink(self._tmp_path)
        super().tearDown()


# ---------------------------------------------------------------------------
# check_winner
# ---------------------------------------------------------------------------

class TestCheckWinner(unittest.TestCase):
    def test_no_winner_empty_board(self):
        self.assertIsNone(mod.check_winner([" "] * 9))

    def test_winning_lines(self):
        cases = [
            # (board, expected, description)
            (["X", "X", "X", " ", " ", " ", " ", " ", " "], "X", "top row"),
            ([" ", " ", " ", "O", "O", "O", " ", " ", " "], "O", "middle row"),
            ([" ", " ", " ", " ", " ", " ", "X", "X", "X"], "X", "bottom row"),
            (["X", " ", " ", "X", " ", " ", "X", " ", " "], "X", "left col"),
            ([" ", "O", " ", " ", "O", " ", " ", "O", " "], "O", "middle col"),
            ([" ", " ", "X", " ", " ", "X", " ", " ", "X"], "X", "right col"),
            (["X", " ", " ", " ", "X", " ", " ", " ", "X"], "X", "main diagonal"),
            ([" ", " ", "O", " ", "O", " ", "O", " ", " "], "O", "anti diagonal"),
        ]
        for board, expected, desc in cases:
            with self.subTest(line=desc):
                self.assertEqual(mod.check_winner(board), expected)

    def test_draw(self):
        # X O X / O X O / O X O — no winner, board full
        self.assertEqual(
            mod.check_winner(["X", "O", "X", "O", "X", "O", "O", "X", "O"]),
            "draw",
        )

    def test_no_winner_partial_board(self):
        self.assertIsNone(
            mod.check_winner(["X", "O", " ", " ", "X", " ", " ", " ", " "])
        )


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

    def test_save_produces_valid_json(self):
        mod.save_state(mod.default_state())
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertTrue(mod._is_valid_state(data))

    def test_save_cleans_up_tempfile_on_replace_failure(self):
        """If os.replace fails, the sibling tempfile must not leak."""
        dir_ = os.path.dirname(self._tmp_path)
        before = set(os.listdir(dir_))
        with mock.patch.object(mod.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                mod.save_state(mod.default_state())
        after = set(os.listdir(dir_))
        # Only the pre-existing temp state file should remain.
        new_files = after - before
        self.assertEqual(new_files, set(), f"Leaked temp files: {new_files!r}")


class TestStateIORelativePath(unittest.TestCase):
    """STATE_FILE with no directory component should still work."""

    def setUp(self):
        self._orig_state_file = mod.STATE_FILE
        self._orig_cwd = os.getcwd()
        self._tmp_dir = tempfile.mkdtemp()
        os.chdir(self._tmp_dir)
        mod.STATE_FILE = "state.json"  # bare filename, no directory

    def tearDown(self):
        mod.STATE_FILE = self._orig_state_file
        os.chdir(self._orig_cwd)
        # Clean up
        for name in os.listdir(self._tmp_dir):
            os.unlink(os.path.join(self._tmp_dir, name))
        os.rmdir(self._tmp_dir)

    def test_save_with_bare_filename(self):
        mod.save_state(mod.default_state())
        self.assertTrue(os.path.exists("state.json"))
        with open("state.json") as f:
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
        _play_x_wins_top_row()
        state = mod.load_state()
        self.assertEqual(state["winner"], "X")

    def test_o_winning_move_sets_winner(self):
        # O takes 3,4,5 (middle row wins)
        # X: 0, 1, 8 (no win); O: 3, 4, 5
        mod.cmd_move(0)  # X
        mod.cmd_move(3)  # O
        mod.cmd_move(1)  # X
        mod.cmd_move(4)  # O
        mod.cmd_move(8)  # X (no win)
        mod.cmd_move(5)  # O wins
        state = mod.load_state()
        self.assertEqual(state["winner"], "O")
        # Turn must NOT toggle after a win
        self.assertEqual(state["turn"], "O")

    def test_move_after_win_ignored(self):
        _play_x_wins_top_row()
        mod.cmd_move(5)  # should be ignored
        state = mod.load_state()
        self.assertEqual(state["board"][5], " ")

    def test_draw_detection(self):
        _play_draw()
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

    def test_render_contains_abort_button(self):
        output = self._capture_render()
        self.assertIn("Abort Game", output)

    def test_render_contains_new_game_button(self):
        output = self._capture_render()
        self.assertIn("New Game", output)

    def test_render_mid_game_shows_marks_and_opponent_turn(self):
        """Most common render path: game in progress with a mix of marks."""
        mod.cmd_move(4)  # X
        mod.cmd_move(0)  # O
        output = self._capture_render()
        # Title reflects next player's turn
        self.assertIn("X's turn", output)
        # Abort is available mid-game
        self.assertIn("Abort Game", output)
        # Occupied cells render in their player color; empty cells are clickable
        self.assertIn("color=red", output)   # X
        self.assertIn("color=blue", output)  # O
        self.assertIn("param1=move", output)

    def test_render_aborted_game_no_abort_button(self):
        mod.cmd_abort()
        output = self._capture_render()
        self.assertNotIn("Abort Game", output)
        self.assertIn("New Game", output)

    def test_render_winner_shows_winner(self):
        _play_x_wins_top_row()
        output = self._capture_render()
        self.assertIn("X wins", output)
        self.assertNotIn("Abort Game", output)

    def test_render_draw_shows_draw(self):
        _play_draw()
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
# main(argv) dispatch — in-process tests (fast)
# ---------------------------------------------------------------------------

class TestMainDispatch(_TmpStateFile, unittest.TestCase):
    """Test main(argv) directly without spawning subprocesses."""

    def _capture_main(self, argv):
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with redirect_stdout(out_buf):
            orig_stderr = sys.stderr
            sys.stderr = err_buf
            try:
                mod.main(argv)
            finally:
                sys.stderr = orig_stderr
        return out_buf.getvalue(), err_buf.getvalue()

    def test_no_args_renders(self):
        mod.cmd_new()
        out, _ = self._capture_main([])
        self.assertIn("TTT:", out)

    def test_new_creates_state(self):
        self._capture_main(["new"])
        state = mod.load_state()
        self.assertEqual(state, mod.default_state())

    def test_move_updates_state(self):
        mod.cmd_new()
        self._capture_main(["move", "4"])
        self.assertEqual(mod.load_state()["board"][4], "X")

    def test_abort_sets_inactive(self):
        mod.cmd_new()
        self._capture_main(["abort"])
        self.assertFalse(mod.load_state()["active"])

    def test_invalid_move_arg_prints_error_and_leaves_state_unchanged(self):
        mod.cmd_new()
        before = mod.load_state()
        _, err = self._capture_main(["move", "notanumber"])
        self.assertIn("invalid cell index", err)
        self.assertEqual(mod.load_state(), before)

    def test_move_without_arg_falls_through_to_render(self):
        mod.cmd_new()
        out, _ = self._capture_main(["move"])
        self.assertIn("TTT:", out)

    def test_unknown_arg_falls_through_to_render(self):
        mod.cmd_new()
        out, _ = self._capture_main(["unknown_command"])
        self.assertIn("TTT:", out)


# ---------------------------------------------------------------------------
# CLI dispatch (subprocess) — smoke tests that the script is executable
# end-to-end via `python3 plugin.py <args>`.
# ---------------------------------------------------------------------------

class TestCLISubprocessSmoke(unittest.TestCase):
    """A couple of subprocess tests to verify the __main__ hook actually fires.

    The bulk of dispatch logic is covered by TestMainDispatch in-process; we
    only need a smoke test here to catch things like a broken __main__ guard.
    """

    def setUp(self):
        fd, self._tmp_path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.unlink(self._tmp_path)

    def tearDown(self):
        if os.path.exists(self._tmp_path):
            os.unlink(self._tmp_path)

    def _run(self, *args):
        return subprocess.run(
            [sys.executable, _PLUGIN_PATH] + list(args),
            capture_output=True,
            text=True,
            env={**os.environ, "TICTACTOE_STATE_FILE": self._tmp_path},
        )

    def test_new_then_render_via_subprocess(self):
        result = self._run("new")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(os.path.exists(self._tmp_path))

        result = self._run()
        self.assertEqual(result.returncode, 0)
        self.assertIn("TTT:", result.stdout)

    def test_move_via_subprocess(self):
        self._run("new")
        result = self._run("move", "4")
        self.assertEqual(result.returncode, 0)
        with open(self._tmp_path) as f:
            data = json.load(f)
        self.assertEqual(data["board"][4], "X")


if __name__ == "__main__":
    unittest.main()
