# test_app.py
# Tests for the app, using fake replies. Nothing here calls the Claude API.
# Run: python -m unittest test_app -v

import json
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import ask_page
import library
import rag
import streamlit_app

ROOT = Path(__file__).parent
APP = str(ROOT / "streamlit_app.py")
ARTICLES = ROOT / "data" / "elife" / "articles.json"
QUESTIONS = ROOT / "eval" / "questions.json"
FAKE_KEY = "fake-key-for-tests"
LONG_PASSAGE = "The robot is blue. " + "It walks on water every day. " * 60 + "SECRET ENDING."
URL = "https://elifesciences.org/articles/12345"
CREDIT = {"authors": ["Ana One", "Ben Two", "Cy Three"], "copyright": "© 2020, One et al",
          "licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0/"}


def fake_answer(question, loaded=None):
    source = {"number": 1, "title": "Blue *robots*", "published_at": "2020-10-08", "url": URL,
              "passages": [LONG_PASSAGE], "cited": True}
    unused = {**source, "number": 2, "title": "Unused article", "cited": False}
    return {"question": question, "answer": "The robot is blue [1].", "best_score": 0.6,
            "sources": [source, unused], "warnings": [],
            "tokens": {"input": 2000, "output": 400},
            "claude_seconds": 1.0, "total_seconds": 1.2}


def page_text(at):
    """All the text on the page, joined together."""
    parts = [*at.markdown, *at.caption, *at.warning, *at.info, *at.error, *at.exception]
    return "\n".join(str(part.value) for part in parts)


class AppTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.articles = self.folder / "articles.json"
        self.save_credit(CREDIT)
        # Never touch the real key, index, daily count or API.
        self.start(patch.object(library, "ARTICLES_FILE", self.articles))
        self.start(patch.object(ask_page, "ENV_FILE", self.folder / "no.env"))
        self.start(patch.object(ask_page, "INDEX_FILES", [self.articles]))
        self.start(patch.object(ask_page, "USAGE_FILE", self.folder / "usage.db"))
        self.start(patch.object(ask_page, "load_search_once", lambda: None))
        self.start(patch.dict(os.environ, {ask_page.KEY_NAME: FAKE_KEY}))
        self.start(patch("anthropic.Anthropic", side_effect=AssertionError("real API used")))
        self.api = self.start(patch.object(rag, "answer_question", side_effect=fake_answer))
        streamlit_app.st.cache_data.clear()

    def save_credit(self, credit):
        self.articles.write_text(json.dumps([{"url": URL, **credit}]), encoding="utf-8")

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def open_app(self):
        return AppTest.from_file(APP, default_timeout=30).run()

    def ask(self, at, question="What colour is it?"):
        at.text_input(key="ask_question").set_value(question)
        return at.button(key="ask_button").click().run()

    # ---- When the API is called ----
    def test_only_ask_calls_the_api(self):
        at = self.open_app()
        at.run()
        at.button(key="ask_example_2").click().run()
        self.assertEqual(at.text_input(key="ask_question").value, streamlit_app.EXAMPLES[2])
        at.text_input(key="ask_question").set_value("Typed, but not sent").run()
        self.assertEqual(self.api.call_count, 0)

        self.ask(at, "What colour is it?")
        at.run()  # a page refresh keeps the answer without asking again
        ask_page.ask("What colour is it?", at.session_state["ask_state"])  # so does a double click
        self.assertEqual(self.api.call_count, 1)
        self.assertIn("The robot is blue", page_text(at))

    # ---- What is shown ----
    def test_page(self):
        at = self.open_app()
        self.assertEqual(at.title[0].value, "Biology Research Explorer")
        self.assertIn("Answers come from 200 eLife research summaries and can be wrong. Many "
                      "studies are in animals or cells. This is not medical advice.", page_text(at))
        self.assertEqual(len(at.exception), 0)

    def test_answer_and_full_credit(self):
        text = page_text(self.ask(self.open_app()))
        for expected in ["The robot is blue", "Ana One, Ben Two, Cy Three", "2020 · Licence: [CC BY",
                         "Blue \\*robots\\*", f"[Read it on eLife]({URL})", "© 2020, One et al",
                         "[CC BY 4\\.0](https://creativecommons.org/licenses/by/4.0/)",
                         "Extract from the eLife digest", "Only the eLife digest was used",
                         "Response time", "0.0004"]:
            self.assertIn(expected, text)
        for hidden in ["Unused article", "SECRET ENDING"]:
            self.assertNotIn(hidden, text)

    def test_citations_jump_only_to_real_sources(self):
        sources = [{"number": 1}, {"number": 2}]
        linked = ask_page.link_citations("One [1]. Both [1, 2]. Fake [7]. [x](javascript:1)", sources)
        self.assertIn("One [\\[1\\]](#source-1)", linked)
        self.assertIn("[\\[1\\]](#source-1)[\\[2\\]](#source-2)", linked)
        self.assertIn("Fake \\[7\\]", linked)
        self.assertNotIn("](javascript", linked)

    def test_long_author_lists_are_shortened(self):
        self.save_credit({**CREDIT, "authors": ["Ana One", "Ben Two", "Cy Three", "Di Four"]})
        text = page_text(self.ask(self.open_app()))
        self.assertIn("Ana One, Ben Two, Cy Three et al\\.", text)
        self.assertIn(f"[All authors]({streamlit_app.CREDITS_LINK})", text)
        self.assertNotIn("Di Four", text)
        self.assertEqual(streamlit_app.short_authors(["A", "B", "C"]), "A, B, C")

    def test_credits_file_has_every_author(self):
        credits = (ROOT / "CREDITS.md").read_text(encoding="utf-8")
        for article in json.loads(ARTICLES.read_text(encoding="utf-8")):
            self.assertIn(", ".join(article["authors"]), credits)

    def test_species_names_are_italic(self):
        def show(text):
            return ask_page.link_citations(text, [{"number": 1}])
        self.assertEqual(show("The *M. tuberculosis* germ [1]"),
                         "The *M\\. tuberculosis* germ [\\[1\\]](#source-1)")
        self.assertEqual(show("(*E. coli*), *C. elegans*."), "\\(*E\\. coli*\\), *C\\. elegans*\\.")

    def test_only_simple_italics_are_allowed(self):
        for text in ["**bold**", "***both***", "2*3 and 4*5", "* a list", "*[x](https://bad.example)*",
                     "*![x](https://bad.example/a.png)*", "*<b>x</b>*", "*`code`*", "*open",
                     "*https://bad.example*", "*x**", "*two\n\nparagraphs*"]:
            self.assertEqual(ask_page.link_citations(text, []), ask_page.plain(text), text)

    def test_usage_statistics_are_off(self):
        with open(ROOT / ".streamlit" / "config.toml", "rb") as file:
            self.assertIs(tomllib.load(file)["browser"]["gatherUsageStats"], False)

    # ---- One row per paragraph ----
    def answer_with(self, answer, passages=None):
        """Show an answer that has two sources, and return the app."""
        def reply(question, loaded=None):
            result = fake_answer(question)
            for source in result["sources"]:
                source["cited"] = True
                source["passages"] = passages or [LONG_PASSAGE]
            return {**result, "answer": answer}
        self.api.side_effect = reply
        return self.ask(self.open_app())

    def studies(self, at):
        """What is on the right of each row, as a list of texts."""
        rows = []
        for row in range(len(at.columns) // 2)[1:]:  # the first pair holds the titles
            rows.append("\n".join(m.value for m in at.columns[row * 2 + 1].markdown))
        return rows

    def test_paragraph_with_two_sources_shows_both(self):
        [row] = self.studies(self.answer_with("The robot is blue [2]. It walks [1, 2]."))
        self.assertLess(row.index("Unused article"), row.index("Blue \\*robots"))  # as cited
        self.assertEqual(row.count("Read it on eLife"), 2)

    def test_source_cited_again_is_shorter(self):
        passages = ["The robot is blue. " + "Filler words go here now. " * 12
                    + "Batteries power the motor."]
        at = self.answer_with(
            "The robot is blue [1].\n\nBatteries power its motor [1].\n\nThe robot is blue [1].",
            passages)
        first, second, third = self.studies(at)
        self.assertIn("“The robot is blue", first)
        self.assertIn("Read it on eLife", first)
        self.assertIn("Batteries power the motor", second)  # matches its own paragraph
        self.assertNotIn("Batteries", first)
        self.assertEqual(third, "[\\[1\\] Full details above](#source-1)")  # no repeated extract
        for row in (second, third):
            self.assertIn("Full details above](#source-1)", row)
            self.assertNotIn("Read it on eLife", row)
        for once in ["Ana One", "Licence: ", "© 2020", "Extract from the eLife digest"]:
            self.assertEqual(page_text(at).count(once), 1, once)

    def test_paragraph_without_a_citation_has_an_empty_side(self):
        first, second = self.studies(self.answer_with("Some background.\n\nThe robot is blue [1]."))
        self.assertEqual(first, "")
        self.assertIn("Read it on eLife", second)

    def test_made_up_citation_shows_no_source(self):
        self.assertEqual(ask_page.cited_in("Fake [7].", [{"number": 1}]), [])
        self.assertEqual(ask_page.cited_in("Mixed [7, 1].", [{"number": 1}]), [{"number": 1}])

    def test_ask_another_question(self):
        at = self.ask(self.open_app())
        self.assertEqual(at.title[0].value, "What colour is it?")
        at.button(key="ask_another").click().run()
        self.assertEqual(at.title[0].value, "Biology Research Explorer")
        self.assertEqual(at.text_input(key="ask_question").value, "")
        self.assertEqual(at.session_state["ask_state"]["asked"], 1)  # still counted
        self.assertEqual(self.api.call_count, 1)

    def test_error_keeps_the_question(self):
        self.api.side_effect = RuntimeError("x")
        with self.assertLogs("ask_page", "ERROR"):
            at = self.ask(self.open_app(), "What colour is it?")
        self.assertEqual(at.text_input(key="ask_question").value, "What colour is it?")

    def test_long_questions_have_smaller_headings(self):
        self.assertEqual([ask_page.heading_size("a" * size) for size in (80, 81, 160, 161, 300)],
                         ["short", "medium", "medium", "long", "long"])

    def test_no_sources_column_without_sources(self):
        self.assertIn("The study behind it", [h.value for h in self.ask(self.open_app()).header])

        def no_article(question, loaded=None):
            return {**fake_answer(question), "answer": rag.NO_ARTICLE, "sources": []}
        self.api.side_effect = no_article
        at = self.ask(self.open_app())
        self.assertNotIn("The study behind it", [h.value for h in at.header])
        self.assertEqual(len(at.columns), 0)  # the reply uses the full width

    def test_unexpected_links_are_not_shown(self):
        self.save_credit({**CREDIT, "licence_url": "javascript:alert(1)"})
        text = page_text(self.ask(self.open_app()))
        self.assertIn("CC BY 4", text)
        self.assertNotIn("javascript", text)

    def test_extract_is_short_and_relevant(self):
        extract = ask_page.best_extract([LONG_PASSAGE], "A blue robot")
        self.assertTrue(extract.startswith("The robot is blue."))
        self.assertLessEqual(len(extract.split()), 40)
        self.assertEqual(ask_page.best_extract(["Short one."], "x"), "Short one.")

    def test_extracts_are_whole_sentences(self):
        extract = lambda text, answer: ask_page.best_extract([text], answer)
        text = "Cats sleep often. Mice prefer cheese. Dogs chase balls."
        self.assertEqual(extract(text, "mice cheese"), "Mice prefer cheese.")
        self.assertEqual(extract(text, "mice cheese dogs balls chase"),
                         "Mice prefer cheese. Dogs chase balls.")
        # A pair of more than 40 words is not used, and neither sentence is cut.
        first, second = "Alpha " + "word " * 24 + "end.", "Bravo " + "word " * 24 + "end."
        self.assertEqual(extract(f"{first} {second}", "alpha bravo"), first)
        # Exactly 40 words is kept whole, and 41 is cut.
        self.assertEqual(extract("One " + "word " * 38 + "end.", "x"), "One " + "word " * 38 + "end.")
        cut = extract("One " + "word " * 39 + "end.", "x")
        self.assertEqual((len(cut.split()), cut[-1]), (40, "…"))

    def test_text_cannot_add_links_or_images(self):
        safe = ask_page.plain("![x](https://bad.example/a.png) <b>hi</b> $5")
        for unsafe in ["![", "](", "https:", "<b>", " $"]:
            self.assertNotIn(unsafe, safe)

    def test_bare_addresses_do_not_become_links(self):
        # Streamlit would turn each of these into a link by itself.
        safe = ask_page.plain("www.bad.example http://bad.example HTTPS://bad.example a@bad.example")
        self.assertEqual(safe.count("\u2060"), 4)
        for address in ["www\\.", "http\\:", "HTTPS\\:", "a\\@"]:
            self.assertNotIn(address, safe)

    def test_examples_come_from_the_dev_questions(self):
        questions = {q["question"]: q for q in json.loads(QUESTIONS.read_text(encoding="utf-8"))}
        chosen = [questions[example] for example in streamlit_app.EXAMPLES]
        self.assertEqual([q["split"] for q in chosen], ["dev"] * 3)
        self.assertEqual([len(q["answers"]) for q in chosen], [1, 1, 2])

    # ---- Limits ----
    def test_empty_and_long_questions(self):
        self.assertIn("type a question", page_text(self.ask(self.open_app(), "   ")))
        self.assertIsNone(ask_page.check_question("a" * 300, 0))
        self.assertIn("300", ask_page.check_question("a" * 301, 0))
        self.assertEqual(self.api.call_count, 0)

    def test_session_limit(self):
        at = self.open_app()
        for number in range(11):
            self.ask(at, f"Question {number}")
            if number < 10:
                at.button(key="ask_another").click().run()
        self.assertEqual(self.api.call_count, 10)
        self.assertIn("limit of 10", page_text(at))

    def test_daily_limit_is_shared_and_resets(self):
        with patch.object(ask_page, "MAX_PER_DAY", 2):
            self.ask(self.open_app(), "First user")
            self.ask(self.open_app(), "Second user")
            third = self.ask(self.open_app(), "Third user")
            self.assertIn("Today's question limit", page_text(third))
            self.assertEqual(self.api.call_count, 2)
            with patch.object(ask_page, "today", lambda: "2999-01-01"):
                self.ask(self.open_app(), "Next day")
            self.assertEqual(self.api.call_count, 3)

    def test_daily_limit_is_100(self):
        self.assertEqual([ask_page.take_daily_place() for _ in range(101)], [True] * 100 + [False])

    # ---- Problems ----
    def test_errors_stay_private(self):
        self.api.side_effect = RuntimeError(f"secret detail {FAKE_KEY}")
        with self.assertLogs("ask_page", "ERROR") as logs:
            at = self.ask(self.open_app(), "What colour is it?")
        for text in (page_text(at), "\n".join(logs.output)):
            self.assertNotIn("secret detail", text)
            self.assertNotIn(FAKE_KEY, text)
        self.assertIn("try again in a minute", page_text(at))
        self.assertEqual(len(at.exception), 0)

    def test_key_from_streamlit_secrets(self):
        os.environ.pop(ask_page.KEY_NAME)
        at = AppTest.from_file(APP, default_timeout=30)
        at.secrets[ask_page.KEY_NAME] = FAKE_KEY
        at.run()
        self.assertEqual(len(at.text_input), 1)  # the page is ready for a question
        self.assertNotIn(FAKE_KEY, page_text(at))

    def check_message(self, message):
        at = self.open_app()
        self.assertIn(message, page_text(at))
        self.assertEqual((len(at.exception), len(at.text_input)), (0, 0))

    def test_missing_key(self):
        os.environ.pop(ask_page.KEY_NAME)
        self.check_message("no API key")

    def test_missing_index(self):
        with patch.object(ask_page, "INDEX_FILES", [self.folder / "nothing"]):
            self.check_message("index is missing")

    def test_missing_packages(self):
        with patch.object(ask_page, "PACKAGES", ["not_a_real_package"]):
            self.check_message("packages are not installed")


if __name__ == "__main__":
    unittest.main()
