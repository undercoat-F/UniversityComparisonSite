import unittest

from crawler.distributed.sqs_queue import deduplication_id


class TestDeduplicationId(unittest.TestCase):
    def test_long_url_fits_sqs_limit(self):
        url = "https://algomau.ca/students/tuition-scholarships-financial-aid/awards-scholarships/" + "x" * 200
        dedup_id = deduplication_id(domain="algomau.ca", url=url, depth=0)
        self.assertLessEqual(len(dedup_id), 128)
        self.assertRegex(dedup_id, r"^[0-9a-f]{64}$")

    def test_same_task_gets_same_id_and_depth_changes_it(self):
        a = deduplication_id(domain="a.ac.uk", url="https://a.ac.uk/x", depth=1)
        self.assertEqual(a, deduplication_id(domain="a.ac.uk", url="https://a.ac.uk/x", depth=1))
        self.assertNotEqual(a, deduplication_id(domain="a.ac.uk", url="https://a.ac.uk/x", depth=2))


if __name__ == "__main__":
    unittest.main()
