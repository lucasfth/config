import unittest
from pathlib import Path

from budget import LIMITS, check


class PromptBudgetTests(unittest.TestCase):
    def test_boundaries(self):
        for name, limit in LIMITS.items():
            with self.subTest(name=name):
                check(name, 'ø' * limit)
                with self.assertRaises(ValueError):
                    check(name, 'ø' * limit + '\n')
                with self.assertRaises(ValueError):
                    check(name, '')

    def test_sources(self):
        for name in ('SOUL.md', 'workspace.md'):
            check(name, Path(__file__).with_name(name).read_text())
