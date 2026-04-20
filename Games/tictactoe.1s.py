#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# <bitbar.title>Tic Tac Toe</bitbar.title>
# <bitbar.version>v1.0</bitbar.version>
# <bitbar.author>Vorflux</bitbar.author>
# <bitbar.author.github>nntnag17</bitbar.author.github>
# <bitbar.desc>Play Tic Tac Toe in your macOS menu bar. Click cells to make moves. Supports abort and start new game.</bitbar.desc>
# <bitbar.dependencies>python3</bitbar.dependencies>

"""
Tic Tac Toe BitBar plugin.

Game state is persisted in ~/Library/Caches/tictactoe_state.json (or the
path given in $TICTACTOE_STATE_FILE). Writes are atomic (write to sibling
temp file, then os.replace) so a crash mid-write never leaves a corrupt
state file.

Invocation modes:
  (no args)     - render the menu bar output
  move <0-8>    - place the current player's mark on the given cell index
  new           - start a new game
  abort         - abort the current game
"""

import json
import os
import sys
import tempfile

SCRIPT_PATH = os.path.abspath(__file__)
STATE_FILE = os.environ.get(
    "TICTACTOE_STATE_FILE",
    os.path.join(os.path.expanduser("~/Library/Caches"), "tictactoe_state.json"),
)

# Board cell indices:
#   0 | 1 | 2
#   ---------
#   3 | 4 | 5
#   ---------
#   6 | 7 | 8
WINNING_LINES = [
    (0, 1, 2), (3, 4, 5), (6, 7, 8),  # rows
    (0, 3, 6), (1, 4, 7), (2, 5, 8),  # cols
    (0, 4, 8), (2, 4, 6),             # diagonals
]

_REQUIRED_KEYS = {"board", "turn", "winner", "active"}

# Player → color for UI rendering.
PLAYER_COLORS = {"X": "red", "O": "blue"}

# Turn-toggle lookup.
_OPPONENT = {"X": "O", "O": "X"}

# Common BitBar suffix for action buttons.
_ACTION_SUFFIX = "terminal=false refresh=true"


def _player_color(player):
    """Return the UI color for a player symbol, falling back to gray."""
    return PLAYER_COLORS.get(player, "gray")


def default_state():
    return {
        "board": [" "] * 9,
        "turn": "X",
        "winner": None,   # "X", "O", "draw", or None
        "active": True,
    }


def _is_valid_state(data):
    """Return True if data looks like a well-formed game state."""
    if not isinstance(data, dict):
        return False
    if not _REQUIRED_KEYS.issubset(data.keys()):
        return False
    if not isinstance(data["board"], list) or len(data["board"]) != 9:
        return False
    return True


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE) as f:
                data = json.load(f)
            if _is_valid_state(data):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return default_state()


def save_state(state):
    """Write state atomically: temp file + os.replace to avoid partial writes."""
    # If STATE_FILE is a bare filename (no directory component), use CWD.
    dir_ = os.path.dirname(STATE_FILE) or "."
    os.makedirs(dir_, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=dir_, suffix=".json")
    committed = False
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(state, f)
        os.replace(tmp_path, STATE_FILE)
        committed = True
    finally:
        if not committed:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def check_winner(board):
    """Return 'X', 'O', 'draw', or None."""
    for a, b, c in WINNING_LINES:
        if board[a] != " " and board[a] == board[b] == board[c]:
            return board[a]
    if " " not in board:
        return "draw"
    return None


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _render_title(winner, turn, active):
    if not active:
        print("TTT: Aborted")
    elif winner == "draw":
        print("TTT: Draw!")
    elif winner:
        print(f"TTT: {winner} wins!")
    else:
        print(f"TTT: {turn}'s turn")


def _render_board(board, in_progress):
    for row in range(3):
        # Visual summary row — use spaces as separator to avoid BitBar treating
        # | as an attribute delimiter inside the label.
        row_cells = [board[row * 3 + col] for col in range(3)]
        display = "  ".join(c if c != " " else "·" for c in row_cells)
        print(f"{display} | font=Menlo size=16")

        # Individual clickable cells as sub-items
        for col in range(3):
            idx = row * 3 + col
            cell = board[idx]
            symbol = cell if cell != " " else "·"
            label = f"  [{row},{col}] {symbol}"

            if in_progress and cell == " ":
                print(
                    f"{label} | bash={SCRIPT_PATH} param1=move param2={idx} "
                    f"{_ACTION_SUFFIX} font=Menlo size=13 color=gray"
                )
            else:
                print(
                    f"{label} | font=Menlo size=13 "
                    f"color={_player_color(cell)}"
                )


def _render_status(winner, turn, active):
    if not active:
        print("Game aborted | color=gray")
    elif winner == "draw":
        print("It's a draw! | color=orange")
    elif winner:
        print(f"Player {winner} wins! | color={_player_color(winner)}")
    else:
        print(f"Player {turn}'s turn | color={_player_color(turn)}")


def _render_actions(in_progress):
    if in_progress:
        print(
            f"Abort Game | bash={SCRIPT_PATH} param1=abort "
            f"{_ACTION_SUFFIX} color=red"
        )
    print(
        f"New Game | bash={SCRIPT_PATH} param1=new "
        f"{_ACTION_SUFFIX} color=green"
    )


def render():
    state = load_state()
    board = state["board"]
    turn = state["turn"]
    winner = state["winner"]
    active = state["active"]
    in_progress = active and winner is None

    _render_title(winner, turn, active)
    print("---")
    print("Tic Tac Toe | font=Menlo size=13")
    print("---")
    _render_board(board, in_progress)
    print("---")
    _render_status(winner, turn, active)
    print("---")
    _render_actions(in_progress)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_move(cell_idx):
    """Place the current player's mark on cell_idx if the move is legal."""
    state = load_state()
    if not state["active"] or state["winner"] is not None:
        return
    board = state["board"]
    if not (0 <= cell_idx <= 8) or board[cell_idx] != " ":
        return
    board[cell_idx] = state["turn"]
    winner = check_winner(board)
    if winner:
        state["winner"] = winner
    else:
        state["turn"] = _OPPONENT[state["turn"]]
    save_state(state)


def cmd_new():
    """Reset to a fresh game."""
    save_state(default_state())


def cmd_abort():
    """Mark the current game as aborted."""
    state = load_state()
    state["active"] = False
    save_state(state)


def main(argv):
    """CLI entry point. argv is the list of args *excluding* the program name."""
    if not argv:
        render()
        return
    if argv[0] == "move" and len(argv) >= 2:
        try:
            cmd_move(int(argv[1]))
        except ValueError:
            print(f"tictactoe: invalid cell index: {argv[1]!r}", file=sys.stderr)
        return
    if argv[0] == "new":
        cmd_new()
        return
    if argv[0] == "abort":
        cmd_abort()
        return
    # Unknown command: fall through to render so the menu bar keeps working.
    render()


if __name__ == "__main__":
    main(sys.argv[1:])
