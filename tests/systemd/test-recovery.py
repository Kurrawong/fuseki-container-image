"""Inject ENOSPC after a successful candidate probe without filling a host disk."""

import errno
import importlib.machinery
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

helper = Path(__file__).resolve().parents[2] / "examples/systemd/manage"
loader = importlib.machinery.SourceFileLoader("manager", str(helper))
spec = importlib.util.spec_from_loader("manager", loader)
m = importlib.util.module_from_spec(spec)
loader.exec_module(m)


class Recovery(unittest.TestCase):
    def test_legacy_installation_refused_before_docker_systemctl_or_mutation(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            site = root / "etc"
            site.mkdir()
            (site / "site.env").write_text("IMAGE=legacy:local\nADMIN_PASSWORD=legacy-secret\n")
            (site / "shiro.ini").write_text("[users]\nadmin=${ADMIN_PASSWORD},admin\n")
            (root / "inputs/batch").mkdir(parents=True)
            (root / "inputs/current").symlink_to("batch")
            for gen in ("gen.Old00001", "gen.Old00002"):
                release = root / "releases" / gen
                db = release / "base/databases/ds"
                db.mkdir(parents=True)
                (db / "generation.json").write_text(gen)
                (release / "config.ttl").touch()
                (release / "complete").touch()
            (root / "current").symlink_to(root / "releases/gen.Old00002")
            # No registry or rollback marker existed in the previous schema. It accepted either basename.
            env = dict(line.split("=", 1) for line in (site / "site.env").read_text().splitlines())
            env.update(PATH="/nonexistent", FUSEKI_RELEASE_ROOT=str(root), FUSEKI_SITE=str(site))

            def contents():
                return {
                    p.relative_to(root): p.readlink() if p.is_symlink() else None if p.is_dir() else p.read_bytes()
                    for p in root.rglob("*")
                }

            def refused(*args, reason):
                result = subprocess.run(
                    [sys.executable, helper, *args], env=env, capture_output=True, text=True, check=False
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)

            before = contents()
            for args in [("reload",), ("check",), ("serve",), ("stop",), ("rollback", "gen.Old00001")]:
                with self.subTest(args=args):
                    refused(*args, reason="legacy or unregistered")
                    self.assertEqual(contents(), before)
            (root / "current").unlink()  # abandoned legacy builds with no selected link are foreign too
            before = contents()
            refused("reload", reason="legacy or unregistered")
            self.assertEqual(contents(), before)
            fresh = root / "fresh"
            (fresh / "releases").mkdir(parents=True)
            env["FUSEKI_RELEASE_ROOT"] = str(fresh)
            refused("reload", reason="legacy/incomplete site.env")
            self.assertEqual(list(fresh.iterdir()), [fresh / "releases"])

    def test_out_of_space_and_failed_recovery(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            releases, reg = root / "releases", root / "registry"
            releases.mkdir()
            reg.mkdir()
            with patch.multiple(m, ROOT=root, RELEASES=releases, REG=reg):
                new, old, previous = ["gen." + c * 32 for c in "abc"]
                for gen in (new, old, previous):
                    d = releases / gen
                    d.mkdir()
                    s = d.stat()
                    m.store(reg / gen, m.canonical({"inode": [s.st_dev, s.st_ino]}))
                m.point("current", old)
                m.point("rollback", previous)
                save = m.store

                def fail_after_probe(file, data):
                    if file == releases / new / "verified":
                        raise OSError(errno.ENOSPC, "injected metadata ENOSPC")
                    save(file, data)

                def fail_to_restore(gen, wait):
                    if gen == old:
                        raise ValueError("previous service unavailable")

                with (
                    patch.object(m, "store", fail_after_probe),
                    patch.object(m, "ready"),
                    patch.object(m, "ctl"),
                    patch.object(m, "guard_unit"),
                    patch.object(m, "probe", fail_to_restore),
                ):
                    with self.assertRaisesRegex(ValueError, "previous service unavailable") as error:
                        m.activate(new)
                    self.assertEqual(error.exception.__context__.errno, errno.ENOSPC)
                self.assertEqual(m.selected("current"), old)
                self.assertEqual(m.selected("rollback"), previous)
                self.assertTrue((root / "pending.json").exists())
                with self.assertRaisesRegex(ValueError, "refusing collection"):
                    m.collect()
                self.assertFalse((reg / "switch-reserve").exists())
                with patch.object(m, "ctl") as ctl, patch.object(m, "probe") as probe:
                    m.recover()
                    ctl.assert_called_once_with("start")
                    probe.assert_called_once_with(old, True)
                self.assertFalse((root / "pending.json").exists())
                self.assertEqual(m.selected("current"), old)
                self.assertEqual(m.selected("rollback"), previous)


if __name__ == "__main__":
    unittest.main()
