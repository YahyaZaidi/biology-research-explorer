# ask_page.py
# The question box, limits, API key and answer. streamlit_app.py uses it.

import importlib.util
import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st

from library import ARTICLES_FILE, INDEX_FOLDER

# rag.py and search.py are imported inside functions below. They are slow to load, and
# this way the page can still show a clear message if a package is missing.

ROOT = Path(__file__).parent
ENV_FILE = ROOT / ".env"
KEY_NAME = "ANTHROPIC_API_KEY"
INDEX_FILES = [INDEX_FOLDER, ARTICLES_FILE]
USAGE_FILE = ROOT / "data" / "ask_usage.db"
PACKAGES = ["anthropic", "chromadb", "dotenv", "huggingface_hub", "onnxruntime", "tokenizers"]

MAX_CHARACTERS = 300
MAX_PER_SESSION = 10
MAX_PER_DAY = 100  # across all users
EXTRACT_WORDS = 40

FAILED = "Sorry, that question couldn't be answered right now. Please try again in a minute."

log = logging.getLogger(__name__)


# ---------------- Setup ----------------
def prepare_key():
    """Look for the API key in .env, then in Streamlit secrets. Returns only True or False."""
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE)
    if not os.environ.get(KEY_NAME):
        try:
            os.environ[KEY_NAME] = st.secrets[KEY_NAME]
        except (KeyError, FileNotFoundError):  # no such secret, or no secrets file
            return False
    return bool(os.environ[KEY_NAME])


def find_setup_problem():
    """Return a clear message if the page can't work, or None if all is well."""
    if any(importlib.util.find_spec(name) is None for name in PACKAGES):
        return "Asking questions isn't available: some packages are not installed."
    if not all(path.exists() for path in INDEX_FILES):
        return "Asking questions isn't available: the article index is missing."
    if not prepare_key():
        return "Asking questions isn't available: no API key has been set up."
    return None


@st.cache_resource(show_spinner=False)
def load_search_once():
    """Load the model and index one time, and share them between all users."""
    from search import load_search
    return load_search()


# ---------------- Limits ----------------
def today():
    return datetime.now(timezone.utc).date().isoformat()


def take_daily_place():
    """Count one question for today. Returns False if today's limit is already reached."""
    with closing(sqlite3.connect(USAGE_FILE, timeout=10)) as database, database:
        database.execute(
            "CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, questions INTEGER)")
        database.execute("INSERT OR IGNORE INTO usage VALUES (?, 0)", (today(),))
        # Checking and adding in one step means two users can't both take the last place.
        update = database.execute(
            "UPDATE usage SET questions = questions + 1 WHERE day = ? AND questions < ?",
            (today(), MAX_PER_DAY))
        return update.rowcount == 1


def check_question(question, asked):
    """Return a message if this question can't be sent, or None if it can."""
    if not question:
        return "Please type a question first."
    if len(question) > MAX_CHARACTERS:
        return f"Please keep your question under {MAX_CHARACTERS} characters."
    if asked >= MAX_PER_SESSION:
        return f"You've reached the limit of {MAX_PER_SESSION} questions for this session."
    return None


# ---------------- Asking ----------------
def ask(question, state):
    """Ask one question, and save the answer or a message in state."""
    if state["result"] and state["result"]["question"] == question:
        return  # a double click: keep the answer we already have
    state["result"] = None
    state["message"] = check_question(question, state["asked"])
    if state["message"]:
        return
    start = time.perf_counter()
    try:
        if not take_daily_place():
            state["message"] = "Today's question limit has been reached. Please try again tomorrow."
            return
        state["asked"] += 1
        from rag import answer_question
        result = answer_question(question, load_search_once())
    except Exception as error:
        # Log only the type of error: the details could contain something private.
        log.error("Asking failed: %s", type(error).__name__)
        state["message"] = FAILED
        return
    result["wait_seconds"] = time.perf_counter() - start  # includes loading, the first time
    state["result"] = result


# ---------------- Showing the answer ----------------
def plain(text):
    """Escape special characters, so text can't add its own links, images or formatting."""
    paragraphs = [" ".join(paragraph.split()) for paragraph in text.split("\n\n")]
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~$<>:&@])", r"\\\1", "\n\n".join(paragraphs))


def main_words(text):
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 3}


def best_extract(passages, answer):
    """The stretch of up to 40 words that shares the most words with the answer."""
    from rag import split_sentences
    answer_words = main_words(answer)
    best, best_score = "", -1
    for passage in passages:
        sentences = split_sentences(passage)
        for position in range(len(sentences)):  # always start at the start of a sentence
            words = " ".join(sentences[position:]).split()
            extract = " ".join(words[:EXTRACT_WORDS])
            score = len(main_words(extract) & answer_words)
            if score > best_score:
                best_score = score
                best = extract + ("…" if len(words) > EXTRACT_WORDS else "")
    return best


def show_result(result, show_source):
    """Show the answer. show_source is the function that shows each cited source."""
    from rag import cost_of
    st.markdown(f"**{plain(result['question'])}**")
    st.markdown(plain(result["answer"]))
    for warning in result["warnings"]:
        st.warning(plain(warning))
    cited = [source for source in result["sources"] if source["cited"]]
    if cited:
        st.markdown("#### Sources")
    for source in cited:
        show_source(source, result["answer"])
    st.caption(f"Response time: {result['wait_seconds']:.1f} seconds · "
               f"Cost: \\${cost_of(result['tokens']):.4f}")


# ---------------- The page ----------------
def use_example(example):
    st.session_state["ask_question"] = example


def show_questions(examples, show_source):
    """The examples, question box, Ask button and answer."""
    problem = find_setup_problem()
    if problem:
        st.info(problem)
        return

    # One dictionary for this user. It is kept while the page stays open.
    state = st.session_state.setdefault(
        "ask_state", {"asked": 0, "result": None, "message": None})

    st.caption("Try an example, then click Ask:")
    for number, example in enumerate(examples):
        st.button(example, key=f"ask_example_{number}", on_click=use_example, args=(example,))

    question = st.text_input("Your question", key="ask_question", max_chars=MAX_CHARACTERS)
    if st.button("Ask", type="primary", key="ask_button"):
        with st.spinner("Searching the articles... The first question takes a little longer."):
            ask(question.strip(), state)

    if state["message"]:
        st.warning(state["message"])
    if state["result"]:
        show_result(state["result"], show_source)
    st.caption(f"Questions left in this session: {max(0, MAX_PER_SESSION - state['asked'])}")
