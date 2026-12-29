# streamlit_app.py
# Biology Research Explorer: ask questions about 200 openly licensed eLife digests.
# Run: python -m streamlit run streamlit_app.py

import json
import re

import streamlit as st

from ask_page import best_extract, plain, show_questions
from library import ARTICLES_FILE

NAME = "Biology Research Explorer"
NOTE = ("Answers come from 200 eLife research summaries and can be wrong. "
        "Many studies are in animals or cells. This is not medical advice.")
DIGEST_NOTE = "Only the eLife digest was used, not the full paper. Formatting was removed."
EXAMPLES = [
    "Can eating at the wrong time of day make you more forgetful?",             # animals
    "How many years of life can you lose after breaking a bone in later life?",  # people
    "What affects when flu outbreaks start and how bad they get?",              # two articles
]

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


def show_source(source, answer):
    """Show one source with the credit that its licence asks for."""
    credit = load_credits()[source["url"]]
    st.markdown(f"**\\[{source['number']}\\] {plain(source['title'])}**")
    st.markdown(plain(f"{', '.join(credit['authors'])} ({source['published_at'][:4]})"))
    details = [make_link("Read the article on eLife", source["url"], ARTICLE_LINK),
               "Licence: " + make_link(credit["licence"], credit["licence_url"], LICENCE_LINK)]
    if credit["copyright"]:
        details.append(plain(credit["copyright"]))
    st.markdown(" · ".join(details))
    st.caption("Extract from the eLife digest")
    st.markdown("> " + plain(best_extract(source["passages"], answer)))
    st.caption(DIGEST_NOTE)


def main():
    st.set_page_config(page_title=NAME, page_icon="🧬")
    st.title(NAME)
    st.info(NOTE)
    show_questions(EXAMPLES, show_source)


if __name__ == "__main__":
    main()
