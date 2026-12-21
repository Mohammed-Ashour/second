"""Engine-backed check, run only in CI's `engine` job (excluded by default, like `e2e`)."""

import chess
import chess.engine
import pytest

from coach import paths

pytestmark = pytest.mark.engine


def test_stockfish_finds_mate_in_one() -> None:
    sf = paths.find_stockfish()
    if not sf:
        pytest.skip("no Stockfish found")
    board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 4")
    with chess.engine.SimpleEngine.popen_uci(sf) as engine:
        info = engine.analyse(board, chess.engine.Limit(depth=10))
    pv = info.get("pv") or []
    assert pv, "Stockfish returned no principal variation"
    assert pv[0].uci() == "f3f7"  # Qxf7#
