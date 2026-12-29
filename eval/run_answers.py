# eval/run_answers.py
# Runs the test questions through the real answer step and saves everything.
# THIS CALLS THE CLAUDE API, so it costs a little money.
# Run from the project folder: python eval/run_answers.py --part dev
# Parts: dev, holdout.
# Questions that are already saved are skipped, so nothing is paid for twice.

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))  # so we can import the project's own files

from check_questions import load_questions
from rag import (INPUT_PRICE, MIN_SCORE, MODEL, OUTPUT_PRICE, RagError, answer_question,
                 cost_of)
from search import MAX_PER_ARTICLE, TOP_RESULTS, SearchError, load_search

RESULTS_FOLDER = ROOT / "eval" / "results"

def run_question(question, loaded):
    """Ask one question exactly as the app does."""
    result = answer_question(question["question"], loaded)
    cited = sorted(source["number"] for source in result["sources"] if source["cited"])
    return {**question, **result, "citations": cited, "cost": cost_of(result["tokens"])}


def load_results(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as file:
        return json.load(file)["results"]


def save_results(path, part, results):
    settings = {"date": date.today().isoformat(), "part": part, "model": MODEL,
                "cutoff": MIN_SCORE, "chunks kept": TOP_RESULTS,
                "max chunks per article": MAX_PER_ARTICLE,
                "price per million tokens": {"input": INPUT_PRICE, "output": OUTPUT_PRICE}}
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"settings": settings, "results": results}, file, indent=2, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description="Run the questions through Claude.")
    parser.add_argument("--part", choices=["dev", "holdout"], required=True)
    part = parser.parse_args().part
    loaded = load_search()  # load the model once, as the app does

    jobs = [(q["id"], lambda q=q: run_question(q, loaded))
            for q in load_questions() if q["split"] == part]

    path = RESULTS_FOLDER / f"answers_{part}.json"
    results = load_results(path)
    done = {result["id"] for result in results}
    for name, run in jobs:
        if name in done:
            continue
        try:
            results.append(run())
        except (RagError, SearchError) as error:
            print(f"{name}: FAILED: {error}")
            continue
        save_results(path, part, results)  # after each one, so a crash loses nothing
        print(f"{name}: done")


if __name__ == "__main__":
    main()
