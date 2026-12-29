# library.py
# Where the eLife digests and their search index live.

from pathlib import Path

FOLDER = Path(__file__).parent / "data" / "elife"
ARTICLES_FILE = FOLDER / "articles.json"
INDEX_FOLDER = FOLDER / "chroma"
URL_START = "https://elifesciences.org/articles/"


def check_articles(articles):
    """Stop if any article didn't come from eLife."""
    for article in articles:
        if not article["url"].startswith(URL_START):
            raise ValueError(f"{article['url']} is not an eLife article.")
