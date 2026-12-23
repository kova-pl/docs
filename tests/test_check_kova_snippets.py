import unittest

from scripts.check_kova_snippets import extract_kova_blocks


class ExtractKovaBlocksTests(unittest.TestCase):
    def test_extracts_only_kova_fences(self):
        text = """before
```kova
let value = 1
```
```text
ignored
```
"""
        self.assertEqual(extract_kova_blocks(text), ["let value = 1\n"])


if __name__ == "__main__":
    unittest.main()
