"""Offline and opt-in Docker checks for project 02 serial search."""
import os
import tempfile
import threading
import unittest
from pathlib import Path

import workflow_cpu as cpu
import workflow_tree as tree


def create(budget):
    return cpu.create(dict(mode="tree",image="slim",task="",repairs=0,timeout=30,budget=budget),{})


class SearchTest(unittest.TestCase):
    def test_best_first(self):
        log=[]
        def evaluate(number,parent,added,enabled):
            self.assertNotIn(frozenset(enabled),[set(a[1]) for a in log])
            log.append((parent,enabled))
            return .8 if "b" in enabled else .3
        best=tree.policy.search(("a","b","c"),5,evaluate)
        self.assertEqual(best.number,3)
        self.assertEqual(log[-1][0],3)
        self.assertEqual(len(log),5)

    def test_separation(self):
        valid,_=tree.dataset(42,"validation")
        test,answers=tree.dataset(42,"test")
        self.assertEqual(valid,tree.dataset(42,"validation")[0])
        self.assertEqual((len(valid),len(test)),(40,60))
        self.assertTrue(all("label" not in row for row in test+valid))
        self.assertFalse(any(row["key"] in answers for row in valid))
        self.assertEqual(set(answers.values()),set(tree.LABELS))

    def test_limits_cancel(self):
        for value in (False,5,33):
            with self.assertRaises(ValueError):
                create(value)
        event=threading.Event()
        event.set()
        with self.assertRaises(InterruptedError):
            tree.execute(create(6),event,None,None,None)

    @unittest.skipUnless(os.getenv("TEST_CPU_DOCKER"),"requires Docker")
    def test_docker(self):
        job=create(6)
        with tempfile.TemporaryDirectory() as folder:
            cpu.run(Path(folder)/"search.json",job,None,threading.Event())
        self.assertEqual(job["status"],"完成",job.get("error"))
        self.assertEqual(len(job["attempts"]),9)
        self.assertEqual(len(job["tree"]["ablations"]),1)
        self.assertIn(job["id"],cpu.report(job))
        self.assertFalse(job["model"])


if __name__=="__main__":
    unittest.main()
