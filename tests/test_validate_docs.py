import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class ValidateDocsTest(unittest.TestCase):
    def test_current_ai_builders_docs_are_consistent(self):
        result = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "validate_docs.py")],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
