import hashlib, json, unittest
from pathlib import Path

ROOT = Path(__file__).parents[1] / "custom_components/maestro"


class Rigo(unittest.TestCase):
    def test_pinned_copy(self):
        folder = ROOT / "frontend/rigo"
        manifest = (folder / "MANIFEST.json").read_text(encoding="utf-8")
        self.assertEqual(
            hashlib.sha256(manifest.encode()).hexdigest(),
            "64c5e6e9e3aeffe32cbe96692134603633d0426593c88ae825b6337984971671",
        )
        for key, digest in json.loads(manifest)["files"].items():
            file = ROOT / "rigo.py" if key.startswith("py/") else folder / key
            self.assertEqual(hashlib.sha256(file.read_text(encoding="utf-8").encode()).hexdigest(), digest)
        self.assertIn(
            "./rigo/js/index.js?v=2.0.0", (folder.parent / "maestro-panel.js").read_text(encoding="utf-8")
        )
