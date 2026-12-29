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
COLUMN_WIDTHS = [55, 45]  # the answer, then its sources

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
    escaped = re.sub(r"([\\`*_{}\[\]()#+\-.!|~$<>:&@])", r"\\\1", "\n\n".join(paragraphs))
    # Streamlit turns bare web and email addresses into links. An invisible character
    # (a "word joiner") in the middle of the address stops that.
    return re.sub(r"(?i)(?<=http)(?=\\:)|(?<=https)(?=\\:)|(?<=www)(?=\\\.)|(?=\\@)",
                  "\u2060", escaped)


def allow_italics(escaped):
    """Turn *simple words* back into italics, in text that plain() has already escaped.
    Only letters, numbers, spaces, full stops and hyphens may be inside the asterisks."""
    return re.sub(r"(?<![\w*])\\\*([^\W\d_](?:[^\W_]| |\\[.\-]){0,60}(?<! ))\\\*(?!\\\*|\w)",
                  r"*\1*", escaped)


def main_words(text):
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 3}


def possible_extracts(passage):
    """Every single sentence, and every pair of neighbours that fits in 40 words.
    A sentence is only cut short if it is longer than 40 words by itself."""
    from rag import split_sentences
    sentences = split_sentences(passage)
    for position, sentence in enumerate(sentences):
        words = sentence.split()
        if len(words) > EXTRACT_WORDS:
            yield " ".join(words[:EXTRACT_WORDS]) + "…"
            continue
        yield " ".join(words)
        pair = " ".join(sentences[position:position + 2]).split()
        if len(words) < len(pair) <= EXTRACT_WORDS:
            yield " ".join(pair)


def best_extract(passages, answer):
    """The one or two sentences that share the most words with the answer."""
    answer_words = main_words(answer)
    best, best_score = "", (-1, 0)
    for passage in passages:
        for extract in possible_extracts(passage):
            # Most shared words first. On a tie, the shorter extract wins.
            score = (len(main_words(extract) & answer_words), -len(extract.split()))
            if score > best_score:
                best, best_score = extract, score
    return best


def link_citations(answer, sources):
    """Escape the answer, allow italics, and make real citation numbers jump to their source."""
    real = {source["number"] for source in sources}

    def add_links(match):
        numbers = [int(number) for number in re.findall(r"\d+", match[0])]
        if not real.issuperset(numbers):
            return match[0]  # there is no such source, so leave it as plain text
        return "".join(f"[\\[{number}\\]](#source-{number})" for number in numbers)

    return re.sub(r"\\\[\d+(?:\s*,\s*\d+)*\\\]", add_links, allow_italics(plain(answer)))


def split_paragraphs(answer):
    return [part for part in re.split(r"\n\s*\n", answer.strip()) if part.strip()]


def cited_in(paragraph, sources):
    """The real sources that one paragraph cites, in the order it first cites them."""
    by_number = {source["number"]: source for source in sources}
    found = []
    for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", paragraph):
        for number in map(int, group.split(",")):
            if number in by_number and by_number[number] not in found:
                found.append(by_number[number])
    return found


def show_notice(message):
    """A plain message with a thin line on its left (see style.css)."""
    with st.container(key="notice"):
        st.markdown(message)


def show_study(source, paragraph, shown, show_source):
    """One source beside a paragraph: in full the first time, and shorter after that.
    shown remembers which extracts have been used for each source."""
    number = source["number"]
    extract = best_extract(source["passages"], paragraph)
    if number not in shown:
        shown[number] = {extract}
        show_source(source, extract)
        return
    if not any(extract in earlier for earlier in shown[number]):  # don't repeat an extract
        shown[number].add(extract)
        show_extract(extract)
    st.markdown(f"[\\[{number}\\] Full details above](#source-{number})")


def show_extract(extract):
    st.markdown(f"“{plain(extract)}”")


def show_rows(answer, cited, show_source):
    """One row per paragraph: the text on the left, the sources it cites on the right."""
    with st.container(key="row_titles"):
        left, right = st.columns(COLUMN_WIDTHS, gap=None)
        left.header("The answer", anchor=False)
        right.header("The study behind it", anchor=False)
    shown = {}
    for position, paragraph in enumerate(split_paragraphs(answer)):
        studies = cited_in(paragraph, cited)
        kind = "cited" if studies else "uncited"  # style.css shades only cited rows
        with st.container(key=f"row_{kind}_{position}"):
            left, right = st.columns(COLUMN_WIDTHS, gap=None)
            left.markdown(link_citations(paragraph, cited))
            for study in studies:
                if study is not studies[0]:
                    right.divider()
                with right.container(key=f"study_{position}_{study['number']}", gap="small"):
                    show_study(study, paragraph, shown, show_source)


def show_result(result, asked, show_source):
    """The answer. show_source shows the full details of one source."""
    from rag import cost_of
    cited = [source for source in result["sources"] if source["cited"]]
    with st.container(key="answer"):
        if cited:
            show_rows(result["answer"], cited, show_source)
        else:  # no sources, so use the full width
            st.markdown(link_citations(result["answer"], cited))
        for warning in result["warnings"]:
            st.markdown(f"**Please note:** {plain(warning)}")
        st.caption(f"Response time: {result['wait_seconds']:.1f} seconds · "
                   f"Cost: \\${cost_of(result['tokens']):.4f} · "
                   f"Questions left in this session: {max(0, MAX_PER_SESSION - asked)}")


# ---------------- The page ----------------
def use_example(example):
    st.session_state["ask_question"] = example


def ask_another(state):
    """Go back to the home page. The number of questions asked stays the same."""
    state["result"] = state["message"] = None


def heading_size(question):
    """Longer questions get a smaller heading, so the green band stays small."""
    if len(question) <= 80:
        return "short"
    return "medium" if len(question) <= 160 else "long"


def show_answer_page(name, state, show_source):
    question = state["result"]["question"]
    with st.container(key="band"):
        with st.container(key="band_top", horizontal=True, horizontal_alignment="distribute"):
            st.markdown(f"**{name}**", width="content")
            st.button("Ask another question", key="ask_another", type="tertiary",
                      on_click=ask_another, args=(state,))
        with st.container(key=f"question_{heading_size(question)}"):
            st.title(plain(question), anchor=False)
    show_result(state["result"], state["asked"], show_source)


def show_home_page(name, summary, examples, state):
    problem = find_setup_problem()
    clicked = False
    with st.container(key="band"):
        with st.container(key="band_home"):
            st.title(name, anchor=False)
            st.markdown(summary)
        if not problem:
            with st.form("ask_form", border=False):  # a form also lets the Enter key ask
                box, button = st.columns([6, 1], vertical_alignment="bottom")
                question = box.text_input(
                    f"Your question (up to {MAX_CHARACTERS} characters)", key="ask_question",
                    max_chars=MAX_CHARACTERS, placeholder="Type it the way you would say it")
                clicked = button.form_submit_button("Ask", type="primary", key="ask_button",
                                                    width="stretch")
    if problem:
        show_notice(problem)
        return

    message_place = st.empty()
    with st.container(key="examples"):
        st.header("Questions to start with", anchor=False)
        for number, column in enumerate(st.columns(len(examples), gap=None)):
            column.button(examples[number], key=f"ask_example_{number}", type="tertiary",
                          on_click=use_example, args=(examples[number],))

    if clicked:
        message_place.markdown("Searching 200 summaries…")
        ask(question.strip(), state)
        message_place.empty()
        if state["result"]:
            st.rerun()  # draw the page again, this time with the answer
    if state["message"]:
        with message_place.container():
            show_notice(state["message"])


def show_questions(name, summary, examples, show_source):
    """The home page, or the answer page once there is an answer."""
    # One dictionary for this user. It is kept while the page stays open.
    state = st.session_state.setdefault(
        "ask_state", {"asked": 0, "result": None, "message": None})
    if state["result"]:
        show_answer_page(name, state, show_source)
    else:
        show_home_page(name, summary, examples, state)
