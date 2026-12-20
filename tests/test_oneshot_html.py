"""The one-shot explorer can be read offline, even without JavaScript."""
import csv
import re
import unittest

from lab import ROOT
from lab.oneshot_html import render


class OneShotHtmlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / "results/oneshot/cases.tsv").open(encoding="utf-8", newline="") as stream:
            cls.cases = list(csv.DictReader(stream, delimiter="\t"))

    def test_marked_cases_and_thresholds_are_visible_without_scripts(self):
        html = render(self.cases)
        self.assertIn("40 ms or more", html)
        self.assertEqual(re.findall(r'class="failures">([^<]+)', html),
                         ["1 / 60", "59 / 60", "0 / 24", "0 / 24"])
        self.assertEqual(re.findall(r'<select name="(\w+)"', html), ["pair", "tick", "clock", "mode", "finding"])
        self.assertEqual(html.count('data-pair="01"'), 24)
        self.assertEqual(html.count('<option>CLOCK_'), 6)
        ids = re.findall(r'<tr id="(case-\d+)"', html)
        self.assertEqual(len(set(ids)), 168)
        self.assertCountEqual(re.findall(r'href="#(case-\d+)"', html), ids)
        self.assertNotRegex(html, r'(?:href|src)="(?!#)')

    def test_subset_without_kvm_columns_and_exact_limit(self):
        case = dict(self.cases[0], treatment="plain", late_ns="40000000")
        del case["lapic"], case["final_mono_ns"]
        html = render([case, dict(case, guest="custom", late_ns="39999999")])
        self.assertEqual(re.findall(r'class="failures">([^<]+)', html), ["1 / 1", "0 / 1"])
        self.assertEqual(html.count('data-tick="Default"'), 2)
        self.assertIn("39.999999", html)
        self.assertIn("Untraced", html)
        with self.assertRaises(ValueError):
            render([])

    def test_capture_names_are_text_in_filters_points_and_rows(self):
        attack = '"><script>alert(1)</script>'
        html = render([dict(self.cases[0], clock=attack, pair=attack)])
        self.assertNotIn(attack, html)
        self.assertEqual(html.count("<script>"), 1)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("innerHTML", html)
