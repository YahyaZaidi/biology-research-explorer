# Biology Research Explorer

Ask a biology question in everyday words and get a short answer with links to its sources.

Answers come from 200 [eLife digests](https://elifesciences.org), which are plain-English
summaries of research papers. **Answers can be wrong. Many studies are in animals or cells.
This is not medical advice.**

## How it works

1. **Collect:** `fetch_elife.py` downloads digests from
   [eLife's official GitHub repository](https://github.com/elifesciences/elife-article-xml).
   It keeps only articles whose own file says CC BY or CC0.
2. **Index:** `build_index.py` splits each digest into chunks of 150 words, turns them into
   embeddings (lists of numbers that capture meaning) and stores them in Chroma.
3. **Search:** `search.py` finds the 5 chunks closest to your question. If even the best one
   scores under 0.25, the app says it has no article about that, and Claude isn't called.
4. **Answer:** `rag.py` sends those passages to Claude Haiku 5.5, which must answer only from
   them and cite each one. The code checks that every citation number is a real source.
5. **Show:** `streamlit_app.py` shows the answer, with the authors, licence, link and a short
   extract for each cited source.

## Run it

You need Python 3.12, 3.13 or 3.14, and an [Anthropic API key](https://platform.claude.com).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

Make a file called `.env` in this folder, containing one line:

```
ANTHROPIC_API_KEY=your-key-here
```

Then start the app:

```bash
python -m streamlit run streamlit_app.py
```

The first question takes longer, because it downloads the embedding model (about 91 MB). The
digests and index are already included. Each question costs about $0.0004. The app allows 10
questions per session and 100 a day.

Chroma changes its index file slightly when it opens, so git may show it as changed. Don't
commit that: `git restore data/elife/chroma` undoes it.

Run the tests, which never call the API:

```bash
python -m unittest
```

## Test results

There are 36 test questions. The 24 dev questions were used while building. The 12 holdout
questions were run once, after the settings and prompt were fixed.

| Search | Dev | Holdout |
|---|---|---|
| One-article questions: passage with the answer was sent | 14 of 14 | 8 of 8 |
| Two-article questions: both passages were sent | 1 of 3 | 0 of 1 |
| Off-topic questions: stopped before reaching Claude | 4 of 4 | 2 of 2 |

| Answers | Dev | Holdout |
|---|---|---|
| Correct | 15 of 17 | 8 of 9 |
| Partly correct | 1 | 1 |
| Wrong | 0 | 0 |
| Said it couldn't answer | 1 | 0 |
| No-answer and off-topic questions: said so | 7 of 7 | 3 of 3 |
| Animal results that sounded proven in people | 0 | 0 |
| Claims the passages don't support | 1 | 1 |
| Loosely worded claims | 8 | 3 |

**An AI, Claude Code, wrote the questions and graded the answers.** Each question was asked
once, so small differences may be luck. The questions, answers and grades are in `eval/`.

## Known limits

- **Questions that need two articles often get half an answer.** Only 1 of 4 had both passages
  sent, because only the best 5 chunks are used.
- **It only knows 200 digests,** not the full papers or the rest of biology.
- **The citation check shows that a source exists,** not that it supports the sentence. Read the
  extract and the article.
- **Some off-topic questions still reach Claude,** which then has to say the sources don't
  answer them.
- **Claude sometimes mentions sources that don't help,** or cites one for its own caution.
- **The extract is chosen by shared words,** so it may not be the exact supporting sentence.
- **The daily limit is kept in a local file,** so it may reset if a host clears its files. Set a
  spending limit on your API key too.

## Credits and licences

- **Code:** [MIT licence](LICENSE), © 2026 Yahya Zaidi. **This covers the code only.** It doesn't
  cover the eLife digests, or the parts of the index and results that contain their text.
- **eLife digests:** these keep their own licences. 174 are CC BY 4.0, 16 are CC BY 3.0 and 10 are CC0 1.0. `CREDITS.md` lists
  the authors, title, DOI, copyright line and licence of every one. Only the digest is used, not
  the full paper, and formatting was removed. Passages in `eval/results/` come from the same
  digests. eLife and the authors don't endorse this project.
- **Embedding model:** [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2),
  Apache 2.0. It is downloaded when needed and isn't included here.
- **Font:** [Libre Franklin](https://github.com/googlefonts/Libre-Franklin), SIL Open Font
  License 1.1 (see `static/LibreFranklin-OFL.txt`).

Built with [Claude Code](https://claude.com/claude-code).
