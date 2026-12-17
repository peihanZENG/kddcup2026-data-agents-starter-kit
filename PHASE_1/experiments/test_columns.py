from unittest import TestCase

from evaluate import column_metrics, normalized


class ColumnMetricsTest(TestCase):
    def test_normalization(self):
        for value in (" NaN", "none", "<na>", "null", "\r\n", "NaT"):
            self.assertEqual(normalized(value), "")
        self.assertEqual(normalized("0.005"), "0.01")
        self.assertEqual(normalized("-1.005"), "-1.01")
        self.assertEqual(normalized("-0.001"), "0.00")
        self.assertEqual(normalized("2024-1-2"), "2024-01-02")
        self.assertEqual(normalized("2024-01-01 01:00:00+01:00"), "2024-01-01T00:00:00Z")
        self.assertNotEqual(normalized("Aa"), normalized("aa"))

    def test_headers_order_and_duplicates(self):
        gold = [("a", "b"), ("1", "red"), ("2", "blue")]
        pred = [("y", "x"), ("blue", "2.000"), ("red", "1")]
        self.assertTrue(column_metrics(pred, gold)["columns_full"])
        self.assertFalse(column_metrics(pred + [pred[1]], gold)["columns_full"])
        repeated = [("x", "x"), ("1", "1"), ("2", "2")]
        self.assertEqual(column_metrics(pred, repeated)["column_recall"], .5)
        self.assertEqual(column_metrics(repeated, gold)["extra_fraction"], .5)
        self.assertTrue(column_metrics(repeated, repeated)["columns_full"])

    def test_empty_or_auxiliary(self):
        gold = [("x",), ("5",)]
        self.assertFalse(column_metrics([], gold)["columns_full"])
        self.assertFalse(column_metrics(gold[:1], gold)["columns_full"])
        result = column_metrics([("label", "amount"), ("X", "5")], gold)
        self.assertEqual(result["column_recall"], 1)
        self.assertEqual(result["extra_fraction"], .5)
        self.assertFalse(result["columns_full"])
