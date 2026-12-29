# fetch_elife.py
# Collects plain-English "eLife digests" from eLife's official GitHub repo:
# https://github.com/elifesciences/elife-article-xml
# Only articles whose own file says CC BY or CC0 are saved, with their credit details.
# Run: python fetch_elife.py

import argparse
import json
import random
import re
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date
from pathlib import Path

from library import ARTICLES_FILE
from polite_fetch import polite_get

# One fixed version of the repo, so the same seed always picks the same articles.
REPO_VERSION = "3047fb5c159447c04242a5675d74024d6fa4678a"
LIST_URL = ("https://api.github.com/repos/elifesciences/elife-article-xml/git/trees/"
            f"{REPO_VERSION}:articles")
FILE_URL = ("https://raw.githubusercontent.com/elifesciences/elife-article-xml/"
            f"{REPO_VERSION}/articles/")
TIMEOUT = 60  # seconds

SEED = 2026
TARGET = 200         # digests to save
MAX_CHECKED = 1200   # stop after checking this many files
MAX_PER_YEAR = 20
MAX_PER_SUBJECT = 30
GROUPS = 40          # article numbers rise over time, so groups of them spread the years
MIN_WORDS = 100      # shorter digests are probably incomplete

OUTPUT = ARTICLES_FILE
LOG_FILE = OUTPUT.with_name("checked.json")  # what happened to each file, so we can resume
CREDITS_FILE = Path(__file__).parent / "CREDITS.md"

LICENCES = {
    "creativecommons.org/licenses/by/3.0": "CC BY 3.0",
    "creativecommons.org/licenses/by/4.0": "CC BY 4.0",
    "creativecommons.org/publicdomain/zero/1.0": "CC0 1.0",
}
CHANGES = "Only the eLife digest is used, not the full paper. Formatting was removed."


class Skip(Exception):
    """A reason not to save an article."""


# ---------------- Choosing files ----------------
def newest_versions(names):
    """Keep the newest version of each article, in article number order."""
    newest = {}
    for name in names:
        match = re.fullmatch(r"elife-(\d+)-v(\d+)\.xml", name)
        if match:
            number, version = int(match[1]), int(match[2])
            if version > newest.get(number, (0, ""))[0]:
                newest[number] = (version, name)
    return [newest[number][1] for number in sorted(newest)]


def make_groups(names):
    """Split the files into equal groups, oldest first, and shuffle each group."""
    shuffler = random.Random(SEED)
    size = -(-len(names) // GROUPS)  # divide and round up
    groups = [names[start:start + size] for start in range(0, len(names), size)]
    for group in groups:
        shuffler.shuffle(group)
    return groups


def get_file_list():
    response = polite_get(LIST_URL, timeout=TIMEOUT)
    if response is None:
        raise SystemExit("Could not get the file list from GitHub. Try again later.")
    listing = response.json()
    if listing["truncated"]:
        raise SystemExit("GitHub sent an incomplete file list, so nothing was downloaded.")
    return newest_versions([item["path"] for item in listing["tree"]])


# ---------------- Reading one article ----------------
def tidy(element):
    """All the text inside an element, with normal spaces."""
    return " ".join("".join(element.itertext()).split()) if element is not None else ""


def get_licence(details):
    """Return (name, link). Every licence link in the file must agree, or we skip it."""
    links = set()
    for licence in details.findall("permissions/license"):
        for element in licence.iter():
            values = [element.text or "", *element.attrib.values()]
            links.update(v.strip() for v in values if "creativecommons.org" in v)
    names = {LICENCES.get(re.sub(r"^https?://(www\.)?|/(legalcode|deed\.\w+)?$", "", link))
             for link in links}
    if len(names) != 1 or None in names:
        raise Skip("licence not confirmed")
    return names.pop(), sorted(links)[0].replace("http://", "https://")


def get_date(details):
    """The publication date, or "" if the file has no full date. Never guessed."""
    for published in details.findall("pub-date"):
        if published.get("date-type") in ("pub", "publication"):
            try:
                return date(*(int(published.findtext(part))
                              for part in ("year", "month", "day"))).isoformat()
            except (TypeError, ValueError):
                return ""
    return ""


def get_authors(details):
    authors = []
    for person in details.findall("contrib-group/contrib[@contrib-type='author']"):
        name = person.find("name")
        if name is not None:
            parts = [name.findtext("given-names"), name.findtext("surname"), name.findtext("suffix")]
            authors.append(" ".join(part for part in parts if part))
        elif person.find("collab") is not None:
            group = person.find("collab")
            authors.append(" ".join((group.text or "".join(
                tidy(part) for part in group if part.tag != "contrib-group")).split()))
    return [author for author in authors if author]


def get_digest(details):
    for abstract in details.findall("abstract"):
        if "digest" in tidy(abstract.find("title")).lower():
            paragraphs = [tidy(paragraph) for paragraph in abstract.iter("p")]
            # Older files end with a paragraph that holds only the DOI.
            return "\n\n".join(p for p in paragraphs if p and not p.startswith("DOI:"))
    raise Skip("no digest")


def read_article(xml, name):
    """Turn one XML file into a dictionary, or raise Skip with the reason."""
    root = ET.fromstring(xml)
    details = root.find("front/article-meta")
    if details is None:
        raise Skip("no article details")
    title = tidy(details.find("title-group/article-title"))
    links = [item.get("related-article-type") or "" for item in root.iter("related-article")]
    if (root.get("article-type") == "retraction" or title.lower().startswith("retract")
            or any("retract" in link for link in links)):
        raise Skip("retracted")

    text = get_digest(details)
    if len(text.split()) < MIN_WORDS:
        raise Skip("digest too short")
    licence, licence_url = get_licence(details)
    article = {
        "url": f"https://elifesciences.org/articles/{re.match(r'elife-(\d+)', name)[1]}",
        "title": title,
        "source": "eLife",
        "published_at": get_date(details),
        "text": text,
        "authors": get_authors(details),
        "journal": tidy(root.find("front/journal-meta/journal-title-group/journal-title")),
        "doi": details.findtext("article-id[@pub-id-type='doi']") or "",
        "copyright": tidy(details.find("permissions/copyright-statement")),  # CC0 has none
        "licence": licence,
        "licence_url": licence_url,
        "changes": CHANGES,
        "subjects": [tidy(subject) for subject in details.findall(
            "article-categories/subj-group[@subj-group-type='heading']/subject")],
        "file": name,
    }
    needed = ["title", "authors", "journal", "doi", "published_at", "subjects"]
    if licence != "CC0 1.0":
        needed.append("copyright")
    missing = [field for field in needed if not article[field]]
    if missing:
        raise Skip("missing " + ", ".join(missing))
    return article


def file_year(xml):
    """The publication year, even for a file we skip."""
    details = ET.fromstring(xml).find("front/article-meta")
    return get_date(details)[:4] if details is not None else ""


def make_credit(article):
    """The full credit line for an article (see CREDITS.md)."""
    names = ", ".join(article["authors"])
    copyright_line = f"{article['copyright']}. " if article["copyright"] else ""
    return (f"{names} ({article['published_at'][:4]}). {article['title']}. {article['journal']}. "
            f"https://doi.org/{article['doi']}. {copyright_line}"
            f"{article['licence']} ({article['licence_url']}). {article['changes']}")


# ---------------- Saving ----------------
def load_json(path, empty):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else empty


def save_json(path, content):
    """Write a temporary file first, so a crash can't leave a half-written one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_file = path.with_suffix(".tmp")
    temp_file.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
    temp_file.replace(path)


# ---------------- Main program ----------------
def check_file(name, articles):
    """Download one file. Returns its outcome and year, and adds it to articles if saved."""
    response = polite_get(FILE_URL + name, timeout=TIMEOUT)
    if response is None:
        return {"outcome": "download failed", "year": ""}
    year = ""
    try:
        year = file_year(response.content)
        article = read_article(response.content, name)
        if sum(a["published_at"][:4] == year for a in articles) >= MAX_PER_YEAR:
            raise Skip("year full")
        subject = article["subjects"][0]
        if sum(a["subjects"][0] == subject for a in articles) >= MAX_PER_SUBJECT:
            raise Skip("subject full")
    except Skip as reason:
        return {"outcome": str(reason), "year": year}
    except ET.ParseError:
        return {"outcome": "unreadable file", "year": year}
    articles.append(article)
    return {"outcome": "saved", "year": year}


def collect(groups, articles, checked, target):
    """Take one file from each group in turn, until we have enough."""
    waiting = [list(group) for group in groups]
    while any(waiting):
        for group in waiting:
            if len(articles) >= target or len(checked) >= MAX_CHECKED:
                return
            if not group:
                continue
            name = group.pop(0)
            if name in checked:
                continue  # done in an earlier run
            result = check_file(name, articles)
            if result["outcome"] == "download failed":
                print(f"FAILED {name}", flush=True)  # not logged, so the next run tries it again
                continue
            checked[name] = result
            if result["outcome"] == "saved":
                save_json(OUTPUT, articles)
            save_json(LOG_FILE, checked)
            if sum(a["published_at"][:4] == result["year"] for a in articles) >= MAX_PER_YEAR:
                group.clear()  # this group is mostly from a year that is already full
            if len(checked) % 50 == 0:
                print(f"checked {len(checked)}, saved {len(articles)}", flush=True)


def write_credits(articles):
    """Write CREDITS.md, with one credit line for every digest."""
    lines = ["# Credits", "",
             f"This project includes {len(articles)} eLife digests from "
             "<https://github.com/elifesciences/elife-article-xml>.",
             "eLife and the authors don't endorse this project.", ""]
    lines += [f"- {make_credit(article)}" for article in articles]
    CREDITS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Collect openly licensed eLife digests.")
    parser.add_argument("--target", type=int, default=TARGET, help="digests to have in total")
    target = parser.parse_args().target
    articles, checked = load_json(OUTPUT, []), load_json(LOG_FILE, {})
    if len(articles) < target:
        collect(make_groups(get_file_list()), articles, checked, target)

    write_credits(articles)
    print(f"\nChecked: {len(checked)}  Saved: {len(articles)}")
    for reason, count in Counter(item["outcome"] for item in checked.values()).most_common():
        print(f"  {reason}: {count}")


if __name__ == "__main__":
    main()
