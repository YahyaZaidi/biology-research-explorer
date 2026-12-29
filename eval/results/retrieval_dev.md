# Retrieval results

## Settings

- date: 2026-12-29
- split: dev
- questions: 24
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

- questions: 14
- article in top 20: 14
- article in best 5: 14
- quote sent: 14
- quote not sent, but answered another way: 0
- right article ranked 1st: 14
- ranks: [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
- wrongly rejected: 0

## two_articles

- questions: 3
- articles in best 5: {'both': 2, 'one': 1, 'neither': 0}
- quotes sent: {'both': 1, 'one': 1, 'neither': 1}
- wrongly rejected: 0

## no_answer

- questions: 3
- under the cutoff: 0
- best scores: [0.508, 0.452, 0.505]

## off_topic

- questions: 4
- under the cutoff: 4
- best scores: [0.141, 0.18, 0.126, 0.235]

## Failures

- **e23** How do tiny worms protect themselves from harmful bacteria in their food?
  - Missing quote: "sending a body-wide signal that shut down the digestive system"
  - Likely cause: right article, and the quote's chunk was in the top 20 but not kept (quote's chunk ranked 8)
- **e25** Are people whose bodies are wearing out faster than normal more likely to get seriously ill? (partly answered)
  - Missing quote: "aging faster had a greater risk of poor health, developing chronic diseases or dying earlier"
  - Likely cause: right article, and the quote's chunk was in the top 20 but not kept (quote's chunk ranked 8)
- **e25** Are people whose bodies are wearing out faster than normal more likely to get seriously ill? (partly answered)
  - Missing quote: "had a roughly 25 percent higher risk of developing cancer"
  - Likely cause: article was in the top 20, but not kept in the best 5 (quote's chunk ranked 38)

## Quote not sent, but answered another way

- **e25** (part) Are people whose bodies are wearing out faster than normal more likely to get seriously ill?
  - Sent instead: "Age-related biological changes that increase the risk of disease and disability progress rapidly in some people"
  - Says faster ageing changes raise the risk, but not that a study measured it.
