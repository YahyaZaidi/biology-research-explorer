# test_rag.py
# Tests for the sentence, merge and citation code. They never call the Claude API.
# Run: python -m unittest test_rag -v

import unittest
from unittest.mock import patch

import rag
from chunking import chunk_text

# 5 sentences, 16 words. With size 6 and overlap 2 the chunks are:
#   0: One two three. Four five six
#   1: five six seven. Eight nine ten.
#   2: nine ten. Eleven twelve thirteen. Fourteen
#   3: thirteen. Fourteen fifteen sixteen.
TEXT = "One two three. Four five six seven.\n\nEight nine ten. Eleven twelve thirteen. Fourteen fifteen sixteen."


def make_chunk(number, text=TEXT):
    return {"chunk_number": number, "text": chunk_text(text, 6, 2)[number]}


@patch.object(rag, "CHUNK_SIZE", 6)
@patch.object(rag, "CHUNK_OVERLAP", 2)
class TestPassages(unittest.TestCase):
    def test_chunk_at_very_start(self):
        self.assertEqual(rag.make_passages([make_chunk(0)], TEXT),
                         ["One two three. Four five six seven."])

    def test_chunk_at_very_end(self):
        self.assertEqual(rag.make_passages([make_chunk(3)], TEXT),
                         ["Eleven twelve thirteen. Fourteen fifteen sixteen."])

    def test_completes_both_ends(self):
        self.assertEqual(rag.make_passages([make_chunk(1)], TEXT),
                         ["Four five six seven. Eight nine ten."])

    def test_overlapping_chunks_merge_without_repeats(self):
        self.assertEqual(rag.make_passages([make_chunk(1), make_chunk(0)], TEXT),
                         ["One two three. Four five six seven. Eight nine ten."])

    def test_touching_chunks_merge(self):
        # Chunk 0 ends with sentence 2 and chunk 2 starts with sentence 3.
        self.assertEqual(rag.make_passages([make_chunk(0), make_chunk(2)], TEXT),
                         [" ".join(TEXT.split())])

    def test_separate_chunks_stay_separate(self):
        self.assertEqual(rag.make_passages([make_chunk(3), make_chunk(0)], TEXT),
                         ["One two three. Four five six seven.",
                          "Eleven twelve thirteen. Fourteen fifteen sixteen."])

    def test_whole_article_in_one_chunk(self):
        self.assertEqual(rag.make_passages([make_chunk(0, "Just this.")], "Just this."),
                         ["Just this."])

    def test_index_that_does_not_match_article(self):
        with self.assertRaises(rag.RagError):
            rag.make_passages([make_chunk(0)], "A different article.")


class TestSentences(unittest.TestCase):
    def test_abbreviations_do_not_end_a_sentence(self):
        text = "Dr. J. Smith moved to the U.S. Army lab. It opened."
        self.assertEqual(rag.split_sentences(text),
                         ["Dr. J. Smith moved to the U.S. Army lab.", "It opened."])

    def test_quotes(self):
        text = '"Is it safe?" she asked. "Yes." He left.'
        self.assertEqual(rag.split_sentences(text),
                         ['"Is it safe?" she asked.', '"Yes."', "He left."])

    def test_heading_is_its_own_sentence(self):
        self.assertEqual(rag.split_sentences("A heading\n\nSome text."),
                         ["A heading", "Some text."])

    def test_merge_ranges(self):
        self.assertEqual(rag.merge_ranges([(4, 6), (0, 3), (9, 9), (5, 5)]), [(0, 6), (9, 9)])


class TestCitations(unittest.TestCase):
    def test_find_citations(self):
        self.assertEqual(rag.find_citations("One [1]. Two [2, 3]."), {1, 2, 3})

    def test_citation_without_a_source_gives_a_warning(self):
        self.assertEqual(rag.check_citations({1, 7}, [{"number": 1}]),
                         ["The answer cites [7], but there is no source 7."])


if __name__ == "__main__":
    unittest.main()
