import tempfile
import unittest
from pathlib import Path

from tools import gen_help_pack


class HelpPackTests(unittest.TestCase):
    def test_pack_size_and_record_count(self):
        pack = gen_help_pack.build_help_pack()
        self.assertEqual(len(pack), 8 * 384)
        for page in range(8):
            rec = pack[page * 384 : (page + 1) * 384]
            self.assertEqual(len(rec), 384)
            self.assertIn(0, rec)

    def test_topic_pages_pad_all_line_slots(self):
        pack = gen_help_pack.build_help_pack()
        expected_ys = {50 + i * 6 for i in range(gen_help_pack.HELP_TOPIC_SLOTS)}
        for page in range(1, 8):
            rec = pack[page * 384 : (page + 1) * 384]
            pos = 0
            ys = set()
            while rec[pos] != 0:
                if rec[pos] == 1:
                    pos += 2
                    continue
                ys.add(rec[pos])
                pos += 3
                pos = rec.index(0, pos) + 1
            self.assertEqual(ys & expected_ys, expected_ys, f"page {page}")
            self.assertIn(34, ys)
            self.assertIn(162, ys)
            self.assertIn(f"<> {page}/7 I: INDEX  BREAK: EXIT".encode("ascii"), rec)
            header = gen_help_pack.TOPICS[page - 1][0].ljust(21).encode("ascii")
            self.assertIn(header, rec)

    def test_index_matches_topics_and_covers_cpu_and_review(self):
        pack = gen_help_pack.build_help_pack()
        index = pack[:384]
        for idx, (header, _) in enumerate(gen_help_pack.TOPICS, start=1):
            prefix, title = header.split(". ", 1)
            self.assertEqual(prefix, str(idx))
            self.assertIn(title.encode("ascii"), index)
        cpu_page = pack[2 * 384 : 3 * 384]
        for token in (b"PLAY VS CPU", b"CORE", b"LEVEL", b"THINK", b"ON BY DEFAULT", b"ANALYSIS"):
            self.assertIn(token, cpu_page)
        # Study's TAB -> HELP opens page 7 directly.
        self.assertIn(b"REVIEW", pack[7 * 384 : 8 * 384])

    def test_rejects_ampersand_and_overflow(self):
        allowed = gen_help_pack._load_allowed_glyphs()
        with self.assertRaises(ValueError):
            gen_help_pack.validate_span(34, 37, 0x06, "A & B", allowed=allowed, context="amp")
        with self.assertRaises(ValueError):
            gen_help_pack.validate_span(34, 50, 0x06, "0123456789ABCDE", allowed=allowed, context="clip")
        with self.assertRaises(ValueError):
            gen_help_pack.validate_span(165, 37, 0x06, "X", allowed=allowed, context="row")

    def test_cli_writes_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "help_pack.bin"
            rc = gen_help_pack.main(["--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertEqual(out.read_bytes(), gen_help_pack.build_help_pack())


if __name__ == "__main__":
    unittest.main()
