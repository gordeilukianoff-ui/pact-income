import unittest

from evaluation import Score, cases, evaluate, verify


class EvaluationTests(unittest.TestCase):
    def test_control_isolates_swaps(self):
        def loose(doc, draft):
            return verify(doc, draft, bind_labels=False)

        self.assertEqual(evaluate(loose), Score(25, 25, 75, 25))
        self.assertEqual({c.kind for c in cases() if loose(c.text, c.candidate)}, {"correct", "swapped"})

    def test_acceptance_and_false_acceptance(self):
        self.assertEqual(evaluate(verify), Score(25, 25, 75, 0))
        self.assertEqual(evaluate(lambda *_: False), Score(25, 0, 75, 0))

    def test_equal_amounts_reordered_rows_and_zero(self):
        self.assertTrue(verify("South 0.00\nNorth 0.00\nTotal 0.00", {"North": 0, "South": 0}))

    def test_ambiguous_or_incomplete_input(self):
        for doc in ["North 1.00", "North 1\nTotal 1.00", "North 1.00\nTotal 1.00\nTotal 1.00",
                    "North 1.00\nSouth 0.00\nTotal 1.00", "North 1.00\nTotal 2.00"]:
            self.assertFalse(verify(doc, {"North": 100}))

    def test_no_implicit_coercion(self):
        for value in [True, "1", 1.0]:
            self.assertFalse(verify("North 0.01\nTotal 0.01", {"North": value}))
