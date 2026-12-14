import tempfile
import unittest
from pathlib import Path

import workflow_editor as editor
import workflow_enhance as enhance


class EnhancementTest(unittest.TestCase):
    def test_preview_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            book = dict(title="Delegation", notes={}, items={}, suggestions={},
                        versions=[dict(chapters={"method":"Delegation policy [1]"})],
                        sources={n:dict(id=str(n),title=t,excerpt=t)
                                 for n,t in enumerate(["Policy","Delegation","Biology"],1)})
            result = enhance.preview(directory,book,"method")
            self.assertEqual(result["evidence"],[2])
            self.assertFalse(result["charts"] or result["analysis"])
            payload = dict(section="method",selected=["evidence","appendix"],digest="outdated")
            with self.assertRaises(ValueError):
                enhance.apply(directory,book,payload,"date")
            self.assertFalse(book["notes"])
            payload["digest"] = result["digest"]
            enhance.apply(directory,book,payload,"date")
            self.assertEqual(book["notes"]["kb/method/2"]["refs"],[2])
            self.assertIn("[1]",book["versions"][-1]["enhancement"]["appendix"])
            editor.revise(book,dict(action="restore",index=0))
            self.assertNotIn("enhancement",book["versions"][-1])
            folder = directory/"cross"/"pilot"
            folder.mkdir(parents=True)
            (folder/"results.json").write_text("{}")
            result = enhance.preview(directory,book,"method")
            self.assertTrue(result["warning"])
            self.assertFalse(result["charts"] or result["analysis"])
