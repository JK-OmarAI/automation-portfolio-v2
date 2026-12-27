import unittest
from replay import reproduce, verify


class ReplayTests(unittest.TestCase):
    def test_each_outage_recovers_once(self):
        evidence = reproduce()
        verify(evidence)
        self.assertEqual(len(evidence), 4)

    def test_false_success_and_duplicates_block_evidence(self):
        for key,bad in [("rows",2),("status","PENDING"),("attempts",0),("sheet_rows",0)]:
            data = reproduce()
            data[-1][key] = bad
            with self.assertRaises(ValueError):
                verify(data)

    def test_missing_case_is_not_success(self):
        with self.assertRaises(ValueError):
            verify(reproduce()[:-1])
