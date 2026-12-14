"""CPU agent regression tests. Enable local Docker tests with TEST_CPU_DOCKER=1."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

import workflow_cpu as cpu


class CPUChecks(unittest.TestCase):
    def test_labels(self):
        rows, truth = cpu.dataset("test")
        self.assertEqual(len(rows),10)
        self.assertTrue(all("label" not in r for r in rows))
        self.assertEqual(cpu.evaluate(json.dumps(truth),truth)["macro"],1.0)
        with self.assertRaises(ValueError):
            cpu.evaluate('{"sample":"正常"}',truth)
        with self.assertRaises(ValueError):
            cpu.custom_result('{"test": NaN}')

    def test_limits(self):
        valid=dict(mode="custom",task="mean",image="slim",repairs=1,timeout=20)
        self.assertFalse(cpu.create(valid,dict(secret="local"))["plan"])
        for bad in (dict(timeout=0),dict(repairs=3),dict(image="unknown"),dict(task="")):
            with self.assertRaises(ValueError):
                cpu.create({**valid,**bad},{})

    @unittest.skipUnless(os.getenv("TEST_CPU_DOCKER"),"requires Linux Docker")
    def test_container_and_repair(self):
        job=cpu.create(dict(mode="custom",task="mean",image="slim",repairs=1,timeout=20),{})
        def mock(code):
            message={"content":json.dumps({"code":code})}
            return {"choices":[{"finish_reason":"stop","message":message}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(cpu.lab,"invoke",side_effect=[
                mock("print(1/0)"), mock("import statistics,json;print(json.dumps({'mean':statistics.mean([1,3])}))")]) as api:
            cpu.run(Path(tmp)/"test.json",job,None,threading.Event())
            self.assertEqual(job["status"],"完成",job.get("error"))
            self.assertEqual(job["result"]["metrics"]["mean"],2)
            self.assertIn("ZeroDivisionError",api.call_args.args[1]["messages"][1]["content"])
            with self.assertRaises(ValueError):
                cpu.report(job)

    @unittest.skipUnless(os.getenv("TEST_CPU_DOCKER"),"requires Linux Docker")
    def test_timeout(self):
        name = "research-cpu-"+uuid.uuid4().hex
        env=cpu.docker.DockerEnv(cpu.docker.DockerConfig(name,"tmp",0))
        with self.assertRaisesRegex(ValueError,"超时"):
            env.run_cpu(cpu.inspect_image("slim"),"import time;time.sleep(20)",[],4,threading.Event())
        self.assertNotIn(name,cpu.cli("ps","-a","--format","{{.Names}}"))


if __name__=="__main__":
    unittest.main()
