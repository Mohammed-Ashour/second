import chess
import pytest

from coach.analysis import classify, move_accuracy
from coach.importers import CHESSCOM_RE, LICHESS_RE, AccountError, parse_account
from coach.pawn_engine import PawnEngine


@pytest.fixture(scope="module")
def engine():
    return PawnEngine()


@pytest.mark.parametrize(
    ("text", "platform", "user"),
    [
        ("https://lichess.org/@/SomeUser", "lichess", "SomeUser"),
        ("lichess.org/@/some_user/all", "lichess", "some_user"),
        ("https://www.chess.com/member/hikaru", "chesscom", "hikaru"),
        ("chess.com/players/Some-One", "chesscom", "Some-One"),
    ],
)
def test_parse_links(text, platform, user):
    assert parse_account(text) == [(platform, user)]


def test_regexes_reject_other_sites():
    assert not LICHESS_RE.search("https://example.com/@/x")
    assert not CHESSCOM_RE.search("https://example.com/member/x")


def test_bad_handle():
    with pytest.raises(AccountError):
        parse_account("not a handle!!", "lichess")


def test_classify_and_accuracy():
    assert classify(0.0, True) == "best"
    assert classify(0.06, False) == "inaccuracy"
    assert classify(0.12, False) == "mistake"
    assert classify(0.2, False) == "blunder"
    assert move_accuracy(0) > 99 and move_accuracy(0.3) < 30


def test_pawn_finds_mate_in_one(engine):
    b = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 4")
    for level in ("strong", "max"):
        assert engine.choose(b, level).uci() == "f3f7"


def test_pawn_plays_legal_moves_all_levels(engine):
    b = chess.Board()
    for level in ("beginner", "casual", "club", "strong", "max"):
        assert engine.choose(b, level) in b.legal_moves


def test_underpromotion_avoids_stalemate(engine):
    # Queening on b8 stalemates the black king on a6? Use a known position: K on a8 trapped.
    b = chess.Board("k7/2P5/1K6/8/8/8/8/8 w - - 0 1")
    m = PawnEngine._fix_promotion(b, chess.Move.from_uci("c7c8q"))
    b.push(m)
    assert not b.is_stalemate()
