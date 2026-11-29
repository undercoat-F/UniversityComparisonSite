"""プログラムではないページを学位として保存しないことを確かめる（2026-11 のデータ拡充で見つかった不具合）。

以前は本文を separator=" " で1行にしていたため、メニューの「Postgraduate」とページのどこかの数字だけで、
人のページや FAQ まで学位の行とみなしていた。
"""
import collections
import types
import unittest

from bs4 import BeautifulSoup

from crawler.crawlworker import extract_info, guess_country_from_url, page_text_for_extraction, should_exclude_course_page

NAV = """
<header><a href="/">Home</a><nav><ul>
  <li>Undergraduate</li><li>Postgraduate</li><li>PhD and research degrees</li><li>Fees and funding</li>
</ul></nav></header>
"""
FOOTER = "<footer>Registered charity 1234567. Postgraduate admissions 020 7848 0000</footer>"

PERSON_PAGE = f"""<html><head><title>Dr Jane Jones | Example University</title></head><body>
{NAV}<main><h1>Dr Jane Jones</h1><p>Senior Lecturer in Education.</p>
<p>She completed her PhD at Example University.</p></main>{FOOTER}</body></html>"""

COURSE_PAGE = f"""<html><head><title>MSc Data Science - Example University</title></head><body>
{NAV}<main><header><h1>MSc Data Science</h1></header>
<p>Master degree tuition fee: GBP 15000 per year</p></main>{FOOTER}</body></html>"""


def _degrees(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True)
    stats = types.SimpleNamespace(extraction_drop_stats=collections.Counter())
    return extract_info(stats, page_text_for_extraction(soup), title)


class TestPageTextForExtraction(unittest.TestCase):
    def test_removes_navigation_and_footer(self):
        text = page_text_for_extraction(BeautifulSoup(PERSON_PAGE, "html.parser"))
        self.assertNotIn("Undergraduate", text)
        self.assertNotIn("Registered charity", text)

    def test_keeps_header_with_page_heading(self):
        # ページの見出し（h1）を含む header は本文として残す
        text = page_text_for_extraction(BeautifulSoup(COURSE_PAGE, "html.parser"))
        self.assertIn("MSc Data Science", text)

    def test_one_element_per_line(self):
        text = page_text_for_extraction(BeautifulSoup(COURSE_PAGE, "html.parser"))
        self.assertGreater(len(text.splitlines()), 1)


class TestExtractInfoNoise(unittest.TestCase):
    def test_person_page_has_no_degrees(self):
        # 学位の言葉（PhD）と数字（フッターの番号）が、同じ行にはない
        self.assertEqual(_degrees(PERSON_PAGE), [])

    def test_degree_title_keeps_lines_without_numbers(self):
        # 学位名の行と学費の行が離れているページ（Adelaide の Bachelor of Music など）
        html = """<html><head><title>Bachelor of Music (Honours) - Example University</title></head><body>
        <main><h1>Bachelor of Music (Honours)</h1><p>This degree is available to international students.</p>
        <p>Indicative annual fees</p><p>$47,400</p></main></body></html>"""
        self.assertGreater(len(_degrees(html)), 0)

    def test_course_page_keeps_degree_with_fee(self):
        degrees = _degrees(COURSE_PAGE)
        self.assertEqual(len(degrees), 1)
        self.assertEqual(degrees[0]["price"], 15000)
        self.assertEqual(degrees[0]["currency"], "GBP")


class TestExcludeNonProgramUrls(unittest.TestCase):
    def test_excludes_people_news_and_publications(self):
        for url in [
            "https://www.kcl.ac.uk/people/dr-jane-jones",
            "https://sheffield.ac.uk/mps/people/phd-students/someone",
            "https://umanitoba.ca/science/directory/microbiology/someone",
            "https://www.uregina.ca/stories/2023/01/u-of-r-celebrates-role-of-education.html",
            "http://www.tyndale.ca/publications/psychiatric-disorders",
            "https://www.stir.ac.uk/research/hub/publication/2075530",
        ]:
            with self.subTest(url=url):
                self.assertTrue(should_exclude_course_page(url, ""))

    def test_keeps_course_pages(self):
        for url in [
            "https://www.qmul.ac.uk/postgraduate/taught/coursefinder/t1/2027/precision-musculoskeletal-sciences/",
            "https://www.uow.edu.au/study/courses/bachelor-of-social-science/",
            "https://www.abdn.ac.uk/study/undergraduate/degree-programmes/703/RL23/german-and-sociology-5-year",
        ]:
            with self.subTest(url=url):
                self.assertFalse(should_exclude_course_page(url, ""))


class GuessCountryTest(unittest.TestCase):
    def test_country_from_domain(self):
        for url, country in [
            ("https://www.usask.ca/", "CA"),
            ("https://www.uow.edu.au/study/", "AU"),
            ("https://www.auckland.ac.nz/", "NZ"),
            ("https://www.tcd.ie/", "IE"),
            ("https://www.chester.ac.uk/", "UK"),
            ("https://triareatruckingschool.com", "unknown"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(guess_country_from_url(url), country)


if __name__ == "__main__":
    unittest.main()
