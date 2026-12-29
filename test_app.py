# test_app.py
# Tests for the app, using fake replies. Nothing here calls the Claude API.
# Run: python -m unittest test_app -v

import json
import os
import tempfile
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
        at.button(key="ask_button").click().run()  # so does clicking Ask twice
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
        for expected in ["The robot is blue", "Ana One, Ben Two, Cy Three \\(2020\\)",
                         f"[Read the article on eLife]({URL})", "© 2020, One et al",
                         "[CC BY 4\\.0](https://creativecommons.org/licenses/by/4.0/)",
                         "Extract from the eLife digest", "Only the eLife digest was used",
                         "Response time", "0.0004"]:
            self.assertIn(expected, text)
        for hidden in ["Unused article", "SECRET ENDING"]:
            self.assertNotIn(hidden, text)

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

    def test_text_cannot_add_links_or_images(self):
        safe = ask_page.plain("![x](https://bad.example/a.png) <b>hi</b> $5")
        for unsafe in ["![", "](", "https:", "<b>", " $"]:
            self.assertNotIn(unsafe, safe)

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
        self.assertEqual(len(at.info), 1)  # only the note at the top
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
