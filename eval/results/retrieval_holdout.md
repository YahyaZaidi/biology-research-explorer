# Retrieval results

## Settings

- date: 2026-12-29
- split: holdout
- questions: 12
- articles: 200
- chunks: 627
- embedding model: sentence-transformers/all-MiniLM-L6-v2
- chunk size: 150
- chunk overlap: 30
- candidates: 20
- chunks kept: 5
- max chunks per article: None
- cutoff: 0.25

## one_article

- questions: 8
- article in top 20: 8
- article in best 5: 8
- quote sent: 8
- quote not sent, but answered another way: 0
- right article ranked 1st: 8
- ranks: [1, 1, 1, 1, 1, 1, 1, 1]
- wrongly rejected: 0

## two_articles

- questions: 1
- articles in best 5: {'both': 0, 'one': 1, 'neither': 0}
- quotes sent: {'both': 0, 'one': 1, 'neither': 0}
- wrongly rejected: 0

## no_answer

- questions: 1
- under the cutoff: 0
- best scores: [0.339]

## off_topic

- questions: 2
- under the cutoff: 2
- best scores: [0.113, 0.155]

## Failures

- **e26** How do the bacteria in your tummy change between being a baby and old age?
  - Missing quote: "the range of microorganisms found in the intestine changes dramatically between birth and the age of 3 years"
  - Likely cause: article was in the top 20, but not kept in the best 5 (quote's chunk ranked 6)

## Quote not sent, but answered another way

None
