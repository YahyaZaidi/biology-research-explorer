# eval/report_answers.py
# Turns the saved answers and the hand-written grades into eval/results/answers.md.
# It never calls the Claude API. Run: python eval/report_answers.py

import json
from collections import Counter
from pathlib import Path
from statistics import mean

RESULTS_FOLDER = Path(__file__).parent / "results"
PARTS = ["dev", "holdout"]
ANSWERABLE = {"one_article", "two_articles"}
GRADES = ["correct", "partly correct", "wrong", "said it couldn't answer"]


def load(name):
    with open(RESULTS_FOLDER / name, encoding="utf-8") as file:
        return json.load(file)


def average_line(name, results):
    return (f"- {name} ({len(results)}): ${mean(r['cost'] for r in results):.6f}, "
            f"{mean(r['total_seconds'] for r in results):.1f}s, "
            f"{mean(r['tokens']['input'] for r in results):.0f} tokens in, "
            f"{mean(r['tokens']['output'] for r in results):.0f} out")


def summary(part, results, grades):
    answerable = [r for r in results if r["type"] in ANSWERABLE]
    others = [r for r in results if r["type"] not in ANSWERABLE]
    lines = [f"## {part}", ""]
    if answerable:
        counts = Counter(grades[r["id"]]["grade"] for r in answerable)
        lines += [f"- {grade}: {counts[grade]} of {len(answerable)}" for grade in GRADES]
    lines += [f"- {r['id']} ({r['type']}): {grades[r['id']]['grade']}" for r in others]
    for kind in ("unsupported", "loose"):
        lines.append(f"- {kind} claims: {sum(len(grades[r['id']][kind]) for r in results)}")
    count = sum(grades[r["id"]]["animal_overclaim"] for r in results)
    lines.append(f"- answers that make an animal result sound proven in people: {count}")
    lines.append(average_line("average, all questions", results))
    sent = [r for r in results if r["tokens"]["input"]]
    lines += [average_line("average, only those sent to Claude", sent), ""]
    return lines


def claims(kind, grades):
    lines = [f"## {kind.capitalize()} claims", ""]
    for name, grade in grades.items():
        for claim in grade[kind]:
            lines.append(f"- **{name}**: \"{claim['answer']}\"\n  - Passage: {claim['passage']}")
    return lines + [""]


def full_answer(result, grade):
    lines = [f"### {result['id']}: {result['question']}", "",
             f"Grade: **{grade['grade']}**", "", result["answer"], ""]
    if grade.get("support"):
        lines += ["Passage words that support it:", ""]
        lines += [f"- \"{quote}\"" for quote in grade["support"]] + [""]
    for source in result["sources"]:
        mark = "cited" if source["number"] in result["citations"] else "not cited"
        lines += [f"**[{source['number']}] {source['title']}** ({mark})", source["url"], ""]
        lines += [f"> {passage}\n" for passage in source["passages"]]
    return lines


def main():
    grades = load("answers_grades.json")
    parts = {part: load(f"answers_{part}.json")["results"] for part in PARTS}
    everything = [result for results in parts.values() for result in results]
    lines = ["# Final answers: results", "",
             "Each question was asked once. Claude Code graded the answers by comparing them "
             "with the passages.", ""]
    for part, results in parts.items():
        lines += summary(part, results, grades)
    lines += [f"Total cost: ${sum(r['cost'] for r in everything):.4f}", ""]
    lines += claims("unsupported", grades) + claims("loose", grades)
    lines += ["## Full answers and passages", ""]
    for result in everything:
        lines += full_answer(result, grades[result["id"]])
    (RESULTS_FOLDER / "answers.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:lines.index("## Full answers and passages")]))


if __name__ == "__main__":
    main()
