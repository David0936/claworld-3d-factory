"""Exercise lock recovery, input hashing, and cross-job frame isolation without Blender."""

import json
import os
import socket
import sys
import tempfile
import time
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "skills/industrial-3d-pipeline/scripts"),
)
from core import digest, init, load_tasks, read, save
from farm import claim
from recovery import recover


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        init(self.root)
        (self.root / "source/demo.blend").write_bytes(b"fake")
        src = self.root / "jobs.json"
        jobs = json.loads(src.read_text())
        self.dep = self.root / "assets/material.dat"
        self.dep.write_bytes(b"old0")
        jobs[0].update(dependencies=["assets/material.dat"])
        save(src, jobs)
        self.task = load_tasks(self.root)[0]
        self.task.directory.mkdir()
        claim(self.task, 1, "alpha")
        self.out, self.meta, self.lock = self.task.paths(1)
        self.owner = self.lock / "owner.json"
        self.args = Namespace(node="alpha", frame=1, min_age_minutes=15)

    @unittest.skipUnless(os.name == "posix", "POSIX liveness only")
    def test_live_and_stale(self):
        info = dict(read(self.owner), start=time.time() - 5000, blender_pid=os.getpid())
        save(self.owner, info)
        with self.assertRaisesRegex(ValueError, "运行"):
            recover(self.root, self.task, self.args)
        self.assertTrue(self.owner.is_file())
        with patch("recovery.alive", return_value=False):
            for changed in (
                dict(host=socket.gethostname() + "remote"),
                dict(start=time.time()),
                dict(node="other"),
            ):
                save(self.owner, {**info, **changed})
                with self.assertRaises(ValueError):
                    recover(self.root, self.task, self.args)
            save(self.owner, info)
            recover(self.root, self.task, self.args)
        self.assertFalse(self.lock.exists())
        self.assertTrue(list(self.root.glob("reports/retired-locks/*/owner.json")))
        self.assertTrue(claim(self.task, 1, "beta"))

    def test_changes_to_input(self):
        st = self.dep.stat()
        self.dep.write_bytes(b"new0")
        os.utime(self.dep, ns=(st.st_atime_ns, st.st_mtime_ns))
        with self.assertRaises(RuntimeError):
            self.task.check_inputs()
        self.assertNotEqual(self.task.directory, load_tasks(self.root)[0].directory)
        self.task.inputs[self.dep] = (
            digest(self.dep) + "!",
            load_tasks(self.root)[0].inputs[self.dep][1],
        )
        with self.assertRaises(RuntimeError):
            self.task.check_inputs()

    def test_frame_namespace(self):
        self.out.write_bytes(b"stub")
        record = dict(
            size=self.task.size,
            frame=1,
            wall_s=1,
            version="4.5",
            fps=24,
            bytes=4,
            device="CPU",
            engine="CYCLES",
            sha256=digest(self.out),
        )
        save(self.meta, record)
        self.assertIsNone(self.task.valid(1))
        save(self.meta, dict(record, namespace=self.task.directory.name))
        self.assertTrue(self.task.valid(1))
        self.assertIsNone(self.task.valid(2))


if __name__ == "__main__":
    unittest.main()
