# eval/run_retrieval.py
# Measures how well search finds the right passages. It never calls the Claude API.
# Run from the project folder: python eval/run_retrieval.py --name retrieval_dev
# It uses the dev questions unless you add --split holdout.

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))  # so we can import the project's own files

from build_index import CHUNK_OVERLAP, CHUNK_SIZE, MODEL_NAME, load_articles
from check_questions import load_questions, tidy
from rag import MIN_SCORE, group_by_article
from search import (CANDIDATES, MAX_PER_ARTICLE, TOP_RESULTS, find_candidates,
                    keep_best, load_search)

SETTINGS = {"per_article": MAX_PER_ARTICLE, "sent": TOP_RESULTS, "cutoff": MIN_SCORE}
RESULTS_FOLDER = ROOT / "eval" / "results"
# Other quotes that answer a question fully or partly, chosen by reading the passages.
OTHER_ANSWERS_FILE = ROOT / "eval" / "other_answers.json"


def load_other_answers():
    if not OTHER_ANSWERS_FILE.exists():
        return {}
    with open(OTHER_ANSWERS_FILE, encoding="utf-8") as file:
        return json.load(file)


# ---------------- Measuring one question ----------------
def article_order(chunks):
    """The article URLs in the order they were found, each one once."""
    return list(dict.fromkeys(chunk["url"] for chunk in chunks))


def quote_was_sent(answer, sources):
    """Is this quote inside a passage from the right article?"""
    return any(
        tidy(answer["quote"]) in tidy(passage)
        for source in sources if source["url"] == answer["url"]
        for passage in source["passages"]
    )


def quote_chunk_rank(question, answer, total_chunks, loaded):
    """Where does the chunk holding the quote come, out of every chunk in the index?"""
    everything = find_candidates(question, count=total_chunks, loaded=loaded)
    for rank, chunk in enumerate(everything, start=1):
        if chunk["url"] == answer["url"] and tidy(answer["quote"]) in tidy(chunk["text"]):
            return rank
    return None


def find_cause(answer_result, rejected, settings):
    if answer_result["quote_sent"]:
        return ""
    if rejected:
        return "best score is under the cutoff, so nothing is sent"
    if not answer_result["in_top_20"]:
        return "search missed the article"
    if not answer_result["in_top_5"]:
        return f"article was in the top 20, but not kept in the best {settings['sent']}"
    rank = answer_result["quote_chunk_rank"]
    if rank is None:
        return "right article, but the quote is split between two chunks"
    if rank <= settings["sent"]:
        return f"right article, but the limit of {settings['per_article']} chunks per article dropped it"
    if rank <= CANDIDATES:
        return "right article, and the quote's chunk was in the top 20 but not kept"
    return "right article, but the quote's chunk was outside the top 20"


def measure(question, texts, other_answers, total_chunks, settings, loaded):
    candidates = find_candidates(question["question"], loaded=loaded)
    kept = keep_best(candidates, top=settings["sent"], per_article=settings["per_article"])
    best_score = candidates[0]["score"]  # the original search score, best first
    rejected = best_score < settings["cutoff"]
    sources = [] if rejected else group_by_article(kept, texts)
    found_urls = article_order(kept)

    answers = []
    for answer in question["answers"]:
        url = answer["url"]
        result = {
            **answer,
            "in_top_20": url in article_order(candidates),
            "in_top_5": url in found_urls,
            "rank": found_urls.index(url) + 1 if url in found_urls else None,
            "quote_sent": quote_was_sent(answer, sources),
        }
        if not result["quote_sent"]:
            result["quote_chunk_rank"] = quote_chunk_rank(
                question["question"], answer, total_chunks, loaded)
        result["cause"] = find_cause(result, rejected, settings)
        answers.append(result)

    others = [other for other in other_answers.get(question["id"], [])
              if quote_was_sent(other, sources)]
    return {
        "id": question["id"],
        "type": question["type"],
        "question": question["question"],
        "best_score": round(best_score, 3),
        "rejected": rejected,
        "answers": answers,
        "answered_another_way": [o for o in others if o["covers"] == "full"],
        "partly_answered": [o for o in others if o["covers"] == "part"],
        "kept_chunks": [
            {"title": c["title"], "url": c["url"], "chunk_number": c["chunk_number"],
             "score": round(c["score"], 3)} for c in kept
        ],
        "passages": [
            {"title": s["title"], "url": s["url"], "passages": s["passages"]} for s in sources
        ],
    }


# ---------------- Adding up ----------------
def summarise(results):
    def of_type(name):
        return [result for result in results if result["type"] == name]

    single = of_type("one_article")
    answers = [result["answers"][0] for result in single]
    ranks = [answer["rank"] for answer in answers if answer["rank"]]
    summary = {
        "one_article": {
            "questions": len(single),
            "article in top 20": sum(a["in_top_20"] for a in answers),
            "article in best 5": sum(a["in_top_5"] for a in answers),
            "quote sent": sum(a["quote_sent"] for a in answers),
            "quote not sent, but answered another way": sum(
                not r["answers"][0]["quote_sent"] and bool(r["answered_another_way"])
                for r in single),
            "right article ranked 1st": ranks.count(1),
            "ranks": ranks,
            "wrongly rejected": sum(r["rejected"] for r in single),
        }
    }
    pairs = of_type("two_articles")
    summary["two_articles"] = {"questions": len(pairs)}
    for label, field in [("articles in best 5", "in_top_5"), ("quotes sent", "quote_sent")]:
        counts = [sum(answer[field] for answer in result["answers"]) for result in pairs]
        summary["two_articles"][label] = {
            "both": counts.count(2), "one": counts.count(1), "neither": counts.count(0)}
    summary["two_articles"]["wrongly rejected"] = sum(r["rejected"] for r in pairs)
    for name in ("no_answer", "off_topic"):
        group = of_type(name)
        summary[name] = {
            "questions": len(group),
            "under the cutoff": sum(r["rejected"] for r in group),
            "best scores": [r["best_score"] for r in group],
        }
    return summary


def failure_lines(results):
    lines = []
    for result in results:
        for answer in result["answers"]:
            if not answer["quote_sent"]:
                also = (" (answered another way)" if result["answered_another_way"]
                        else " (partly answered)" if result["partly_answered"] else "")
                lines.append(
                    f"- **{result['id']}** {result['question']}{also}\n"
                    f"  - Missing quote: \"{answer['quote']}\"\n"
                    f"  - Likely cause: {answer['cause']}"
                    f" (quote's chunk ranked {answer['quote_chunk_rank']})")
        if result["type"] == "off_topic" and not result["rejected"]:
            lines.append(f"- **{result['id']}** {result['question']}\n"
                         f"  - Off topic, but scored {result['best_score']}, over the cutoff")
    return lines


def make_report(settings, summary, results):
    lines = ["# Retrieval results", "", "## Settings", ""]
    lines += [f"- {name}: {value}" for name, value in settings.items()]
    for group, numbers in summary.items():
        lines += ["", f"## {group}", ""]
        lines += [f"- {name}: {value}" for name, value in numbers.items()]
    lines += ["", "## Failures", ""] + (failure_lines(results) or ["None"])
    lines += ["", "## Quote not sent, but answered another way", ""]
    another = [
        f"- **{result['id']}** ({other['covers']}) {result['question']}\n"
        f"  - Sent instead: \"{other['quote']}\"\n  - {other['note']}"
        for result in results
        if not all(answer["quote_sent"] for answer in result["answers"])
        for other in result["answered_another_way"] + result["partly_answered"]
    ]
    return "\n".join(lines + (another or ["None"])) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Measure search. Never calls Claude.")
    parser.add_argument("--split", choices=["dev", "holdout"], default="dev")
    parser.add_argument("--name", default="latest", help="name for the result files")
    options = parser.parse_args()

    texts = {article["url"]: article["text"] for article in load_articles()}
    loaded = load_search()  # load the model once
    total_chunks = loaded[1].count()
    questions = [q for q in load_questions() if q["split"] == options.split]
    other_answers = load_other_answers()
    results = [measure(q, texts, other_answers, total_chunks, SETTINGS, loaded)
               for q in questions]

    settings = {
        "date": date.today().isoformat(), "split": options.split,
        "questions": len(questions), "articles": len(texts), "chunks": total_chunks,
        "embedding model": MODEL_NAME, "chunk size": CHUNK_SIZE,
        "chunk overlap": CHUNK_OVERLAP, "candidates": CANDIDATES,
        "chunks kept": SETTINGS["sent"], "max chunks per article": SETTINGS["per_article"],
        "cutoff": SETTINGS["cutoff"],
    }
    summary = summarise(results)
    report = make_report(settings, summary, results)

    RESULTS_FOLDER.mkdir(exist_ok=True)
    data = {"settings": settings, "summary": summary, "results": results}
    with open(RESULTS_FOLDER / f"{options.name}.json", "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
    (RESULTS_FOLDER / f"{options.name}.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
