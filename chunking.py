# chunking.py
# Splits long article text into smaller overlapping pieces.
# Test it with: python -m unittest test_chunking -v


def chunk_text(text, size=150, overlap=30):
    """Split text into a list of overlapping chunks, measured in words.

    In plain English:
    - If overlap is equal to or bigger than size, raise a ValueError.
    - Split the text into words.
    - The first chunk is the first `size` words.
    - Each new chunk starts by repeating the last `overlap` words of the
      chunk before it.
    - Stop once a chunk reaches the end of the text. The last chunk may be
      shorter than `size`.
    - Empty text gives an empty list.

    Each chunk is a string, with one space between words.
    """
    # The overlap must be smaller, or the chunks would never move forward.
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")

    # Split the text into a list of words.
    words = text.split()

    # How far to move forward each time.
    step = size - overlap

    chunks = []
    for start in range(0, len(words), step):
        # Take the next `size` words and join them back into a string.
        chunks.append(" ".join(words[start:start + size]))

        # Stop once a chunk has reached the last word.
        if start + size >= len(words):
            break

    return chunks
