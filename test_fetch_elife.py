# test_fetch_elife.py
# Tests for the eLife collector. Nothing is downloaded.
# Run: python -m unittest test_fetch_elife -v

import unittest
from unittest.mock import patch

import fetch_elife
from fetch_elife import Skip, collect, make_credit, newest_versions, read_article
from library import check_articles

BY = "http://creativecommons.org/licenses/by/4.0/"
CC0 = "http://creativecommons.org/publicdomain/zero/1.0/"
DIGEST = "<abstract><title>eLife digest</title><p>" + "Cells <italic>can</italic> move. " * 40 + "</p><p>DOI: x</p></abstract>"


def make_xml(licence=BY, digest=DIGEST, title="How cells move", copyright_line="© 2020, Lee and Khan",
             year="2020", related="", subject="Cell Biology"):
    statement = f"<copyright-statement>{copyright_line}</copyright-statement>" if copyright_line else ""
    return f"""<article xmlns:xlink="http://www.w3.org/1999/xlink" article-type="research-article"><front>
<journal-meta><journal-title-group><journal-title>eLife</journal-title></journal-title-group></journal-meta>
<article-meta><article-id pub-id-type="doi">10.7554/eLife.00001</article-id>
<article-categories><subj-group subj-group-type="heading"><subject>{subject}</subject></subj-group></article-categories>
<title-group><article-title>{title}</article-title></title-group>
<contrib-group><contrib contrib-type="author"><name><surname>Lee</surname><given-names>Ana</given-names></name></contrib>
<contrib contrib-type="author"><collab>Cell Group<contrib-group><contrib contrib-type="author"><name><surname>Hidden</surname></name></contrib></contrib-group></collab></contrib></contrib-group>
<contrib-group content-type="section"><contrib contrib-type="editor"><name><surname>Editor</surname></name></contrib></contrib-group>
<pub-date date-type="publication"><day>03</day><month>02</month><year>{year}</year></pub-date>
<permissions>{statement}<license xlink:href="{licence}"><license-p>Text</license-p></license></permissions>
{related}<abstract><p>Technical abstract.</p></abstract>{digest}</article-meta></front></article>""".encode()


class ReadArticleTests(unittest.TestCase):
    def skip_reason(self, **changes):
        with self.assertRaises(Skip) as caught:
            read_article(make_xml(**changes), "elife-00001-v1.xml")
        return str(caught.exception)

    def test_saves_digest_and_credit(self):
        article = read_article(make_xml(), "elife-00001-v1.xml")
        self.assertTrue(article["text"].startswith("Cells can move."))
        self.assertNotIn("DOI:", article["text"])
        self.assertNotIn("Technical", article["text"])
        self.assertEqual(article["authors"], ["Ana Lee", "Cell Group"])
        self.assertEqual(article["published_at"], "2020-02-03")
        self.assertEqual(article["url"], "https://elifesciences.org/articles/00001")
        credit = make_credit(article)
        for part in ["Ana Lee, Cell Group", "How cells move", "10.7554/eLife.00001",
                     "© 2020, Lee and Khan", "CC BY 4.0", "creativecommons.org/licenses/by/4.0"]:
            self.assertIn(part, credit)

    def test_cc0_needs_no_copyright_line(self):
        article = read_article(make_xml(licence=CC0, copyright_line=""), "elife-00001-v1.xml")
        self.assertEqual((article["licence"], article["copyright"]), ("CC0 1.0", ""))
        self.assertIn("missing copyright", self.skip_reason(copyright_line=""))

    def test_other_licences_are_skipped(self):
        for licence in ["", "http://creativecommons.org/licenses/by-nc/4.0/",
                        "http://creativecommons.org/licenses/by-nd/4.0/", "http://example.org/by/4.0/"]:
            self.assertEqual(self.skip_reason(licence=licence), "licence not confirmed")

    def test_other_problems_are_skipped(self):
        self.assertEqual(self.skip_reason(digest=""), "no digest")
        self.assertEqual(self.skip_reason(title="Retraction: How cells move"), "retracted")
        self.assertEqual(self.skip_reason(
            related='<related-article related-article-type="retraction-forward"/>'), "retracted")
        self.assertIn("published_at", self.skip_reason(year=""))


class CollectTests(unittest.TestCase):
    def test_newest_version_only(self):
        names = ["elife-00002-v1.xml", "elife-00001-v2.xml", "elife-00001-v10.xml", "README.md"]
        self.assertEqual(newest_versions(names), ["elife-00001-v10.xml", "elife-00002-v1.xml"])

    def test_limits_and_resume(self):
        class Reply:
            content = make_xml()
        articles, checked = [], {}
        groups = [[f"elife-0000{n}-v1.xml" for n in range(6)]]
        with patch.object(fetch_elife, "polite_get", return_value=Reply) as download, \
                patch.object(fetch_elife, "save_json"), patch.object(fetch_elife, "MAX_PER_YEAR", 3):
            collect(groups, articles, checked, target=2)
            self.assertEqual((len(articles), download.call_count), (2, 2))
            collect(groups, articles, checked, target=5)  # carries on, but the year fills up
            self.assertEqual((len(articles), download.call_count), (3, 3))


class LibraryTests(unittest.TestCase):
    def test_only_elife_articles(self):
        elife = {"url": "https://elifesciences.org/articles/00001"}
        check_articles([elife])
        with self.assertRaises(ValueError):
            check_articles([elife, {"url": "https://example.com/articles/00001"}])


if __name__ == "__main__":
    unittest.main()
