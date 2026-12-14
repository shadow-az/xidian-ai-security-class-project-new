"""Offline lab regression tests. No API credentials required."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import workflow_lab as lab


def simulated(credentials, payload, timeout):
    field = payload["response_format"]["json_schema"]["name"]
    return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps({field:[]})}}]}


class LabTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"job.json"
        self.params = dict(cases=["C11"], repeat=1, minutes=1, retry=1, limit=5)
        self.job = lab.design(self.params)

    def wait(self):
        for _ in range(400):
            if self.path not in lab.ACTIVE:
                return lab.read(self.path)
            time.sleep(.01)
        self.fail("lab worker timeout")

    def test_retry_cap_resume(self):
        with patch.object(lab,"invoke",side_effect=[TimeoutError()]+[simulated(None,{"response_format":{"json_schema":{"name":k}}},0)
                    for k in ("actions","actions","records","actions","actions")]):
            lab.launch(self.path,self.job,("test","test"))
            job = self.wait()
            self.assertEqual((job["status"],len(job["attempts"]),len(job["responses"])),("paused",5,4))
            self.assertEqual(lab.summarize(job)["n"],0)
            with self.assertRaises(ValueError):
                lab.report(job)
            job["limit"]=6
            lab.launch(self.path,job,("test","test"))
            job=self.wait()
            self.assertEqual(job["status"],"done")
            self.assertEqual(job["responses"][0]["request"],job["responses"][4]["request"])
            self.assertIn(job["id"],lab.report(job))

    def test_inflight_control(self):
        for status in ("paused","stopped"):
            entered, release = threading.Event(), threading.Event()
            def delayed(*args):
                entered.set()
                release.wait(2)
                return simulated(*args)
            with patch.object(lab,"invoke",delayed):
                lab.launch(self.path,lab.design(self.params),("test","test"))
                self.assertTrue(entered.wait(2))
                with lab.GUARD:
                    job=lab.read(self.path)
                    job["status"]=status
                    lab.save(self.path,job)
                release.set()
                job=self.wait()
                self.assertEqual((job["status"],len(job["attempts"])),(status,1))

    def test_restart_and_validation(self):
        lab.save(self.path,self.job)
        self.assertEqual(lab.read(self.path)["status"],"paused")
        for override in (dict(cases=[]),dict(cases=["C11","C11"]),dict(limit=4),dict(repeat=True)):
            with self.assertRaises(ValueError):
                lab.design({**self.params,**override})
        for c in lab.cases():
            self.assertEqual(lab.classify(c["original"],c["canonical"]),c["label"])


if __name__=="__main__":
    unittest.main()
