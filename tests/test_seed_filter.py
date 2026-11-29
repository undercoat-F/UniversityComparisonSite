"""observer/seed_filter.py: 候補が大学の本体サイトかどうかの判定。例は 2026-11-01 の観測で実際に出たもの。"""
import unittest

from observer.seed_filter import judge_root, matches_university_name, names_by_host

UK_WIKI = "https://en.wikipedia.org/wiki/List_of_universities_in_the_United_Kingdom"
CA_WIKI = "https://en.wikipedia.org/wiki/List_of_universities_in_Canada"
AU_GOV = "https://www.studyaustralia.gov.au/en/plan-your-studies/list-of-australian-universities"


class TestJudgeRoot(unittest.TestCase):
    def test_accepts_country_university_domain(self):
        self.assertEqual(judge_root("https://www.ox.ac.uk", source_url=UK_WIKI), (True, "UK"))
        self.assertEqual(judge_root("https://anu.edu.au", source_url=AU_GOV), (True, "AU"))

    def test_rejects_subdomains_but_allows_www(self):
        self.assertFalse(judge_root("https://admissions.bham.ac.uk", source_url=UK_WIKI)[0])
        self.assertFalse(judge_root("https://news.uq.edu.au", source_url=AU_GOV)[0])

    def test_rejects_other_country_and_non_academic_sites(self):
        # UK の一覧から見つかった米国の大学の学部サイト、クロスワードの解答サイト
        self.assertFalse(judge_root("https://www.arizona.edu", source_url=UK_WIKI)[0])
        self.assertFalse(judge_root("https://crossword-solver.io", source_url=UK_WIKI)[0])

    def test_rejects_excluded_organisations(self):
        self.assertEqual(judge_root("https://www.russellgroup.ac.uk", source_url=UK_WIKI), (False, "excluded_domain"))
        self.assertEqual(judge_root("https://www.uac.edu.au", source_url=AU_GOV), (False, "excluded_domain"))

    def test_canada_requires_name_match(self):
        self.assertEqual(judge_root("https://carleton.ca", source_url=CA_WIKI, names={"Carleton University"}), (True, "CA"))
        self.assertTrue(judge_root("https://www.ubc.ca", source_url=CA_WIKI, names={"University of British Columbia"})[0])
        # スポーツチームのサイト（Bishop's University の検索で見つかった）
        self.assertEqual(
            judge_root("https://gaiters.ca", source_url=CA_WIKI, names={"Bishop's University"}), (False, "name_mismatch")
        )

    def test_rejects_sports_sites_and_magazines_even_if_name_matches(self):
        self.assertEqual(
            judge_root("https://mcgillathletics.ca", source_url=CA_WIKI, names={"McGill University"}), (False, "not_main_site")
        )
        self.assertFalse(judge_root("https://algomathunderbirds.ca", source_url=CA_WIKI, names={"Algoma University"})[0])
        self.assertFalse(judge_root("https://macleans.ca", source_url=CA_WIKI, names={"Maclean's University"})[0])

    def test_unknown_source_accepts_only_academic_apex_domains(self):
        src = "https://example.org/some-list"
        self.assertEqual(judge_root("https://www.example.edu", source_url=src), (True, "unknown"))
        self.assertFalse(judge_root("https://athletics.example.edu", source_url=src)[0])
        self.assertFalse(judge_root("https://www.reddit.com", source_url=src)[0])


class TestHelpers(unittest.TestCase):
    def test_names_by_host_strips_query_suffix(self):
        hits = [{"url": "https://www.carleton.ca/about", "query": "Carleton University official"},
                {"url": "https://carleton.ca/", "query": "Carleton University official site"}]
        self.assertEqual(names_by_host(hits), {"carleton.ca": {"Carleton University"}})

    def test_matches_university_name_by_initials(self):
        self.assertTrue(matches_university_name("unbc.ca", {"University of Northern British Columbia"}))
        self.assertFalse(matches_university_name("gobisons.ca", {"University of Manitoba"}))


if __name__ == "__main__":
    unittest.main()
