# build_index.py
# Splits the saved digests into chunks, embeds them and stores them in Chroma.
# Run: python build_index.py

import json

import chromadb
from chromadb.errors import NotFoundError

from chunking import chunk_text
from embedder import MAX_TOKENS, MODEL_NAME, Embedder
from library import ARTICLES_FILE, INDEX_FOLDER, check_articles

COLLECTION = "articles"

CHUNK_SIZE = 150    # words
CHUNK_OVERLAP = 30  # words
BATCH_SIZE = 1000   # chunks sent to Chroma at a time


def load_articles():
    with open(ARTICLES_FILE, encoding="utf-8") as file:
        articles = json.load(file)
    check_articles(articles)
    return articles


def make_chunks(articles):
    """Return one dictionary per chunk, with its id, text and article details."""
    chunks = []
    for article in articles:
        pieces = chunk_text(article["text"], CHUNK_SIZE, CHUNK_OVERLAP)
        for number, piece in enumerate(pieces):
            chunks.append({
                "id": f"{article['url']}#{number}",
                "text": piece,
                "details": {
                    "title": article["title"],
                    "url": article["url"],
                    "source": article["source"],
                    "published_at": article["published_at"],
                    "chunk_number": number,
                },
            })
    return chunks


def count_too_long(model, texts):
    """Count the chunks with more tokens than the model can read (256)."""
    return sum(count > MAX_TOKENS for count in model.count_tokens(texts))


def replace_collection(client):
    """Delete the old collection, if there is one, and make an empty one."""
    try:
        client.delete_collection(COLLECTION)
    except NotFoundError:
        pass  # first build: nothing to delete
    return client.create_collection(
        COLLECTION,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,  # we make the embeddings ourselves
    )


def store_chunks(collection, chunks, embeddings):
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = chunks[start:start + BATCH_SIZE]
        collection.add(
            ids=[chunk["id"] for chunk in batch],
            documents=[chunk["text"] for chunk in batch],
            metadatas=[chunk["details"] for chunk in batch],
            embeddings=embeddings[start:start + BATCH_SIZE],
        )


def main():
    articles = load_articles()
    chunks = make_chunks(articles)
    if not chunks:
        raise SystemExit("No chunks were made, so the index was not changed.")

    model = Embedder()
    texts = [chunk["text"] for chunk in chunks]
    too_long = count_too_long(model, texts)
    # Embed everything before touching the old index, in case something fails.
    embeddings = model.encode(texts)

    client = chromadb.PersistentClient(path=str(INDEX_FOLDER))
    collection = replace_collection(client)
    store_chunks(collection, chunks, embeddings)

    print(f"Articles: {len(articles)}")
    print(f"Chunks stored: {collection.count()}")
    print(f"Chunks over {MAX_TOKENS} tokens: {too_long}")


if __name__ == "__main__":
    main()
