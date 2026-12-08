"""Bibliographic review hints; not a scientific relevance classifier."""
import unittest
from automation.run_batch import title_review_flags


class TitleReviewFlagsTests(unittest.TestCase):
    def test_known_false_positive(self):
        self.assertEqual(title_review_flags("Far-infrared spectral energy distribution fitting for galaxies near and far"), ["astronomy_title_context"])

    def test_no_broad_spectral_exclusion(self):
        for title in ("Infrared spectra of polymer films", "Spectral analysis of environmental samples", ""):
            with self.subTest(title=title):
                self.assertEqual(title_review_flags(title), [])


if __name__ == "__main__":
    unittest.main()
