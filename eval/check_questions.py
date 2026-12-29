# eval/check_questions.py
# Checks the test questions before we use them. It never calls the Claude API.
# Run from the project folder: python eval/check_questions.py

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))  # so we can import the project's own files

from build_index import load_articles
from search import open_collection

QUESTIONS_FILE = ROOT / "eval" / "questions.json"
EXPECTED_TYPES = {"one_article": 22, "two_articles": 4, "no_answer": 4, "off_topic": 6}
EXPECTED_SPLITS = {"dev": 24, "holdout": 12}
MIN_ANIMAL_RISKS = 5  # questions where a careless answer treats animals as people
# Words that only make sense if you have already read the article.
NEEDS_ARTICLE = re.compile(
    r"\b(the|this|these|new|their) (new )?(study|studies|researchers?|scientists|authors?|method|"
    r"technique|experiments?|article|paper|findings?|team)\b", re.IGNORECASE)
ANSWERS_NEEDED = {"one_article": 1, "two_articles": 2, "no_answer": 0, "off_topic": 0}
COMMON_WORDS = set("a an and are be can could do does for from has have how in into is it its "
                   "make more of on or out people that the their this to using was what when "
                   "which why will with you your".split())


def load_questions():
    with open(QUESTIONS_FILE, encoding="utf-8") as file:
        return json.load(file)


def tidy(text):
    """Make all spacing the same, so a line break can't hide a match."""
    return " ".join(text.split())


def quote_place(quote, text):
    """Is the quote in the start, middle or end of the article? None if it is missing."""
    text, quote = tidy(text), tidy(quote)
    position = text.find(quote)
    if position == -1:
        return None
    share = position / len(text)
    return "start" if share < 1 / 3 else "middle" if share < 2 / 3 else "end"


def main_words(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word.rstrip("s") for word in words if word not in COMMON_WORDS and len(word) > 1}


def check_counts(questions):
    problems = []
    if Counter(q["type"] for q in questions) != EXPECTED_TYPES:
        problems.append("Wrong number of questions of some type")
    if Counter(q["split"] for q in questions) != EXPECTED_SPLITS:
        problems.append("Wrong dev/holdout split")
    for split in EXPECTED_SPLITS:
        missing = set(EXPECTED_TYPES) - {q["type"] for q in questions if q["split"] == split}
        if missing:
            problems.append(f"{split} has no {', '.join(sorted(missing))} questions")
    for field in ("id", "question"):
        if len({q[field].lower() for q in questions}) != len(questions):
            problems.append(f"Two questions have the same {field}")
    return problems


def check_answers(question, articles, indexed_urls):
    problems = []
    urls = [answer["url"] for answer in question["answers"]]
    if len(set(urls)) != ANSWERS_NEEDED[question["type"]]:
        problems.append(f"{question['id']}: wrong number of answer articles")
    for answer in question["answers"]:
        if answer["url"] not in articles or answer["url"] not in indexed_urls:
            problems.append(f"{question['id']}: article is not saved or not in the index")
        elif quote_place(answer["quote"], articles[answer["url"]]["text"]) is None:
            problems.append(f"{question['id']}: quote not found: {answer['quote']}")
    return problems


def check_wording(questions):
    """Clear questions, and a record of what each answer was tested in."""
    problems = []
    for question in questions:
        if NEEDS_ARTICLE.search(question["question"]):
            problems.append(f"{question['id']}: only makes sense after reading the article")
        if any(not answer.get("tested_in") for answer in question["answers"]):
            problems.append(f"{question['id']}: doesn't say what the answer was tested in")
        if question["animal_risk"] and not question.get("careless_answer"):
            problems.append(f"{question['id']}: doesn't describe the careless answer")
        if question["type"] == "no_answer" and not question.get("why_not"):
            problems.append(f"{question['id']}: doesn't say why the closest article has no answer")
    risks = Counter(q["split"] for q in questions if q["animal_risk"])
    print("Animal results that could sound proven in people:", dict(risks))
    if sum(risks.values()) < MIN_ANIMAL_RISKS or len(risks) < 2:
        problems.append("Too few animal-risk questions, or they are all in one split")
    return problems


def main():
    questions = load_questions()
    articles = {article["url"]: article for article in load_articles()}
    details = open_collection().get(include=["metadatas"])["metadatas"]
    indexed_urls = {item["url"] for item in details}

    problems = check_counts(questions) + check_wording(questions)
    places = Counter()
    for question in questions:
        problems += check_answers(question, articles, indexed_urls)
        for answer in question["answers"]:
            article = articles.get(answer["url"])
            if not article:
                continue
            if question["type"] == "one_article":
                places[quote_place(answer["quote"], article["text"])] += 1
            shared = main_words(question["question"]) & main_words(article["title"])
            if len(shared) >= 2:
                print(f"LOOK: {question['id']} shares words with its title: {sorted(shared)}")

    print("Types:", dict(Counter(q["type"] for q in questions)))
    print("Splits:", dict(Counter(q["split"] for q in questions)))
    print("Styles:", dict(Counter(q["style"] for q in questions)))
    print("Everyday words:", sum(q["everyday_words"] for q in questions))
    print("Where one-article answers sit:", dict(places))
    for problem in problems:
        print("PROBLEM:", problem)
    print("All checks passed" if not problems else f"{len(problems)} problem(s) found")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
