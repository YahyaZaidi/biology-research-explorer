# streamlit_app.py
# Biology Research Explorer: ask questions about 200 openly licensed eLife digests.
# Run: python -m streamlit run streamlit_app.py

import json
import re
from pathlib import Path

import streamlit as st

from ask_page import plain, show_extract, show_questions
from library import ARTICLES_FILE

NAME = "Biology Research Explorer"
SUMMARY = ("Short answers to biology questions, from 200 eLife research summaries, "
           "with sources you can check.")
NOTE = ("Answers come from 200 eLife research summaries and can be wrong. "
        "Many studies are in animals or cells. This is not medical advice.")
DIGEST_NOTE = "Only the eLife digest was used, not the full paper. Formatting was removed."
EXAMPLES = [
    "Can eating at the wrong time of day make you more forgetful?",             # animals
    "How many years of life can you lose after breaking a bone in later life?",  # people
    "What affects when flu outbreaks start and how bad they get?",              # two articles
]

REPO = "https://github.com/YahyaZaidi/biology-research-explorer"
FOOTER = (f"Built by Yahya Zaidi · [GitHub]({REPO}) · "
          "[8 of 9 unseen test questions answered correctly]"
          f"({REPO}/blob/main/eval/results/answers.md) (graded by AI)")
CREDITS_LINK = f"{REPO}/blob/main/CREDITS.md"
MAX_AUTHORS = 3
STYLE_FILE = Path(__file__).parent / "style.css"

# Only links that look exactly like these are shown.
ARTICLE_LINK = r"https://elifesciences\.org/articles/\d+"
LICENCE_LINK = r"https://creativecommons\.org/(licenses/by|publicdomain/zero)/\d\.\d/"


@st.cache_data(show_spinner=False)
def load_credits():
    """The authors, copyright and licence of every article, by its web address."""
    with open(ARTICLES_FILE, encoding="utf-8") as file:
        articles = json.load(file)
    return {article["url"]: {name: article[name] for name in
                             ("authors", "copyright", "licence", "licence_url")}
            for article in articles}


def make_link(label, url, pattern):
    """A link, or just the label if the address isn't the kind we expect."""
    return f"[{plain(label)}]({url})" if re.fullmatch(pattern, url) else plain(label)


def short_authors(authors):
    """The first three authors, then "et al." if there are more."""
    names = ", ".join(authors[:MAX_AUTHORS])
    return names + " et al." if len(authors) > MAX_AUTHORS else names


def show_source(source, extract):
    """Show one source in full, with the credit that its licence asks for."""
    credit = load_credits()[source["url"]]
    number = int(source["number"])
    st.html(f'<div id="source-{number}"></div>')  # citation numbers jump here
    st.caption("Extract from the eLife digest")
    show_extract(extract)
    st.markdown(f"**:primary[\\[{number}\\]] {plain(source['title'])}**")

    authors = plain(short_authors(credit["authors"]))
    if len(credit["authors"]) > MAX_AUTHORS:
        authors += f" · [All authors]({CREDITS_LINK})"
    details = [plain(source["published_at"][:4]),
               "Licence: " + make_link(credit["licence"], credit["licence_url"], LICENCE_LINK)]
    if credit["copyright"]:
        details.append(plain(credit["copyright"]))
    st.caption("  \n".join([authors, " · ".join(details), DIGEST_NOTE]))
    st.markdown(f"**{make_link('Read it on eLife', source['url'], ARTICLE_LINK)}**")


def main():
    st.set_page_config(page_title=NAME, layout="wide")
    st.html(STYLE_FILE)
    show_questions(NAME, SUMMARY, EXAMPLES, show_source)
    with st.container(key="note"):
        st.caption(NOTE)
    st.caption(FOOTER)


if __name__ == "__main__":
    main()
