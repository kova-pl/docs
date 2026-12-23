import contextlib
import io
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.check_kova_snippets import check_document, extract_kova_blocks, main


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

    def test_reports_unterminated_kova_fence(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.md"
            path.write_text("```kova\nlet value = 1\n", encoding="utf-8")
            errors = check_document(path)

        self.assertEqual(errors, [f"{path}: unterminated ```kova fence"])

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

    def test_channel_destroy_is_valid_cleanup(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "example.md"
            path.write_text("```kova\nlet results = Channel[i64].new(1)\ndefer results.destroy()\n```\n", encoding="utf-8")
            self.assertEqual(check_document(path), [])

    def test_kova_check_fails_when_compiler_is_missing(self):
        stderr = io.StringIO()
        with TemporaryDirectory() as directory, \
                patch("scripts.check_kova_snippets.os.environ", {}), \
                patch("scripts.check_kova_snippets.shutil.which", return_value=None), \
                patch("sys.argv", ["check_kova_snippets.py", directory, "--kova-check"]), \
                contextlib.redirect_stderr(stderr):
            result = main()

        self.assertEqual(result, 2)
        self.assertIn("requires an executable Kova compiler", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
