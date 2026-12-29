# test_chunking.py
# Run: python -m unittest test_chunking -v

import unittest

from chunking import chunk_text


class TestChunkText(unittest.TestCase):
    def test_1_empty_text_gives_no_chunks(self):
        self.assertEqual(chunk_text("", size=5, overlap=2), [])

    def test_2_short_text_gives_one_chunk(self):
        self.assertEqual(chunk_text("a b c", size=5, overlap=2), ["a b c"])

    def test_3_chunks_overlap(self):
        chunks = chunk_text("a b c d e f g h i j", size=4, overlap=1)
        self.assertEqual(chunks, ["a b c d", "d e f g", "g h i j"])

    def test_4_last_chunk_can_be_shorter(self):
        chunks = chunk_text("a b c d e f", size=4, overlap=1)
        self.assertEqual(chunks, ["a b c d", "d e f"])

    def test_5_overlap_must_be_smaller_than_size(self):
        with self.assertRaises(ValueError):
            chunk_text("a b c", size=4, overlap=4)  # equal
        with self.assertRaises(ValueError):
            chunk_text("a b c", size=4, overlap=5)  # bigger


if __name__ == "__main__":
    unittest.main()
