"""Host search regressions against the Spectrum rules and perft corpus."""

import subprocess
import sys
from pathlib import Path


START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1"
EP = "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1"
PROMOTION = "7k/P7/8/8/8/8/8/7K w - - 0 1"
MATE_IN_ONE = "7k/8/5KQ1/8/8/8/8/8 w - - 0 1"

PERFT = [
    (START, (20, 400, 8902)),
    (
        "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
        (48, 2039, 97862),
    ),
    (
        "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1",
        (6, 264, 9467),
    ),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B1P3/8/PPP2PPP/RNBQK1NR b KQ - 1 8", (28, 1264, 36366)),
    (
        "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/2NP1N2/PPP2PPP/R2Q1RK1 w - - 0 10",
        (40, 1809, 70450),
    ),
    ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", (26,)),
    (EP, (7,)),
    (PROMOTION, (7,)),
]


def main(engine, rules):
    # Windows does not start a relative path written with forward slashes.
    engine, rules = (str(Path(path).resolve()) for path in (engine, rules))

    def run(*args, stdin="", invalid=False):
        result = subprocess.run(
            [engine, *args], input=stdin, text=True, capture_output=True, timeout=15
        )
        if invalid:
            assert result.returncode == 1 and result.stderr and not result.stdout, (
                result
            )
        else:
            assert result.returncode == 0, (args, result.stderr)
        return result.stdout.strip()

    def legal(fen):
        return subprocess.check_output([rules, "--moves", fen], text=True).splitlines()

    for fen, counts in PERFT:
        for depth, count in enumerate(counts, 1):
            actual = run("--fen", fen, "--perft", str(depth))
            assert int(actual) == count, (fen, depth, actual, count)
        result = run("--fen", fen).split()
        assert result[1] in legal(fen), fen
        assert int(result[3]) >= 1 and int(result[5]) <= 1500, (fen, result)

    for suffix in "qrbn":
        assert run("--fen", PROMOTION, "--perft", "0", "a7a8" + suffix) == "1"
    for args in (
        ["e2e5"],
        ["e2e4q"],
        ["--nodes", "0"],
        ["--nodes", "2x"],
        ["--fen", "bad"],
        ["--fen", "8/8/8/8/8/8/8/8 w - - 0 1"],
        ["--fen", "4k3/8/8/4P3/8/8/8/4K3 w - d6 0 1"],
        ["--fen", PROMOTION, "a7a8"],
    ):
        run(*args, invalid=True)

    # Root plus 20 quiet children. Interrupt the next iteration below the root.
    fallback = run("--nodes", "1").split()
    assert fallback[1] in legal(START) and fallback[2:] == ["depth", "0", "nodes", "1"]
    first = run("--nodes", "21")
    assert "depth 1 nodes 21 score" in first
    assert run("--nodes", "30") == first.replace("nodes 21", "nodes 30")
    assert run("--nodes", "1500", "e2e4") == run("--nodes", "1500", "--fen", AFTER_E4)

    assert (
        run("--fen", MATE_IN_ONE, "--nodes", "29")
        == "bestmove g6g7 depth 1 nodes 29 score 29999"
    )
    assert run("--fen", MATE_IN_ONE, "g6g7") == "checkmate"
    assert run("f2f3", "e7e5", "g2g4", "d8h4") == "checkmate"
    assert run("--fen", "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1") == "stalemate"
    assert run("--fen", EP, "--nodes", "8").startswith("bestmove e5d6 depth 1 ")
    assert run("--fen", PROMOTION, "--nodes", "20").startswith(
        "bestmove a7a8q depth 1 "
    )
    poison = run("--fen", "3rk3/8/8/3p4/8/8/8/3QK3 w - - 0 1", "--nodes", "60")
    assert "depth 1 " in poison and "d1d5" not in poison  # ...Rxd5 would win the queen.

    # 21 moves including Ra8+ and Rh1+, each forcing a quiet king move at depth zero.
    rook = "7k/8/5K2/8/8/8/8/R7 w - - 0 1"
    assert "depth 0 " in run("--fen", rook, "--nodes", "23")
    assert "depth 1 " in run("--fen", rook, "--nodes", "24")
    assert run("--fen", rook, "--nodes", "2", "a1h1").startswith("bestmove h8g8 ")

    game = run("--play", stdin="e2e5\ne2e4\nquit\n")
    replies = [
        line.split()[1] for line in game.splitlines() if line.startswith("bestmove ")
    ]
    assert len(replies) == 1 and replies[0] in legal(AFTER_E4), game
    assert game.count("White to move") == 2 and game.count("Illegal move") == 1, game
    assert run("--play", "--fen", MATE_IN_ONE, stdin="g6g7\n").endswith("checkmate")
    print("chess engine perft, search and console tests ok")


if __name__ == "__main__":
    main(*sys.argv[1:])
