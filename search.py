# search.py
# Finds the chunks that best match a question.
# Run: python search.py "How do cells divide?"

import argparse

import chromadb
from chromadb.errors import NotFoundError

from build_index import COLLECTION
from embedder import Embedder
from library import INDEX_FOLDER

CANDIDATES = 20       # chunks to get from Chroma
TOP_RESULTS = 5       # chunks to keep
MAX_PER_ARTICLE = None  # None = no limit
PREVIEW_LENGTH = 200  # characters


class SearchError(Exception):
    """A search problem, with a message that is clear enough to show the user."""


def open_collection():
    if not INDEX_FOLDER.exists():
        raise SearchError("No index found. Run build_index.py first.")
    client = chromadb.PersistentClient(path=str(INDEX_FOLDER))
    try:
        return client.get_collection(COLLECTION, embedding_function=None)
    except NotFoundError:
        raise SearchError("No index found. Run build_index.py first.")


def keep_best(results, top=TOP_RESULTS, per_article=MAX_PER_ARTICLE):
    """Keep the best results. per_article limits each article (None = no limit)."""
    kept = []
    count_per_article = {}
    for result in results:  # already sorted, best first
        url = result["url"]
        if per_article is None or count_per_article.get(url, 0) < per_article:
            kept.append(result)
            count_per_article[url] = count_per_article.get(url, 0) + 1
    return kept[:top]


def load_search():
    """Load the model and index. The app does this once and reuses them."""
    collection = open_collection()
    return Embedder(), collection


def find_candidates(question, count=CANDIDATES, loaded=None):
    """Return the closest chunks, best first, before we choose which to keep."""
    model, collection = loaded or load_search()
    found = collection.query(query_embeddings=model.encode([question]), n_results=count)

    # Chroma returns one list per question. We asked one, so we take the first.
    results = []
    for text, details, distance in zip(
        found["documents"][0], found["metadatas"][0], found["distances"][0]
    ):
        results.append({**details, "text": text, "score": 1 - distance})
    return results


def search(question, loaded=None):
    """Return the best matching chunks, best first."""
    return keep_best(find_candidates(question, loaded=loaded))


def print_results(results):
    for position, result in enumerate(results, start=1):
        preview = result["text"][:PREVIEW_LENGTH]
        print(f"\n{position}. {result['title']}")
        print(f"   Score: {result['score']:.3f}  (chunk {result['chunk_number']})")
        print(f"   {result['url']}")
        print(f"   {preview}...")


def main():
    parser = argparse.ArgumentParser(description="Search the saved digests.")
    parser.add_argument("question", help="your question, in quotes")
    options = parser.parse_args()
    question = options.question.strip()
    if not question:
        parser.error("please type a question")
    try:
        print_results(search(question))
    except SearchError as error:
        raise SystemExit(str(error))


if __name__ == "__main__":
    main()
