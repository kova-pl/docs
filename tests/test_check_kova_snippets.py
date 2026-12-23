import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_kova_snippets import check_document, extract_kova_blocks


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

    def test_rejects_known_drift(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.md"
            path.write_text("```kova\nlet d = Duration.from_ms(5)\n```\n", encoding="utf-8")
            self.assertTrue(check_document(path))

    def test_compiler_checks_are_opt_in(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.md"
            path.write_text("```kova\nlet value = 1\n```\n", encoding="utf-8")
            self.assertEqual(check_document(path), [])


if __name__ == "__main__":
    unittest.main()
