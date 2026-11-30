"""Renders the DKG scripts from src/dirk/dkg.star and runs them against a fake ethdo. The script
lists are plain Starlark that Python also runs, so the module executes here with its imports
stubbed. Run: python3 -m unittest discover -s .github/fixtures"""

import pathlib
import re
import subprocess
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]

# Fails `account create` the first FAILS times, then succeeds; `account info` prints a key.
ETHDO = """#!/bin/sh
count_file="$STUB_DIR/count"
n=$(cat "$count_file" 2>/dev/null || echo 0)
echo $((n + 1)) > "$count_file"
echo "$*" >> "$STUB_DIR/calls"
if [ "$n" -lt "$FAILS" ]; then echo "rpc error: code = DeadlineExceeded" >&2; exit 1; fi
case "$2" in
  info) echo "Composite public key: 0xab$n" ;;
esac
"""


def render():
    """The `run` strings of the ceremony and the extraction, keyed by run_sh name."""
    scripts = {}

    def run_sh(name, run, **_):
        scripts[name] = run
        return types.SimpleNamespace(files_artifacts=["validators"])

    stubs = {
        "../package_io/constants.star": types.SimpleNamespace(
            DIRK_WALLET_NAME="DistributedWallet", DEFAULT_ETHDO_IMAGE="ethdo", VALIDATING_REWARDS_ACCOUNT="0x" + "11" * 20),
        "../package_io/dirk_clusters.star": types.SimpleNamespace(artifact_suffix=lambda cluster: "-" + cluster),
        "./dirk_launcher.star": types.SimpleNamespace(DIRK_GRPC_PORT_NUM=8881),
    }
    module = {"import_module": stubs.__getitem__, "StoreSpec": lambda **kw: kw}
    exec((ROOT / "src/dirk/dkg.star").read_text(), module)
    plan = types.SimpleNamespace(run_sh=run_sh)
    certs = types.SimpleNamespace(ethdo_certs="certs")
    module["run_dkg_ceremony"](plan, ["dirk-a-1"], certs, 2, 2, 3, 0, "a")
    module["extract_dkg_validators_file"](plan, ["dirk-a-1"], certs, 2, 0, "a")
    return scripts


class DkgScriptsTest(unittest.TestCase):
    def run_script(self, script, fails):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="dkg-"))
        (tmp / "ethdo").write_text(ETHDO)
        (tmp / "ethdo").chmod(0o755)
        script = re.sub(r"sleep \d+", "sleep 0", script)
        script = script.replace("/app/ethdo", str(tmp / "ethdo")).replace("/out", str(tmp / "out"))
        result = subprocess.run(["sh", "-c", script], env={"STUB_DIR": str(tmp), "FAILS": str(fails), "PATH": "/usr/bin:/bin"},
                                capture_output=True, text=True, timeout=60)
        calls = (tmp / "calls").read_text().splitlines() if (tmp / "calls").exists() else []
        return result, calls

    def test_ceremony_retries_a_failed_create_and_creates_every_account(self):
        result, calls = self.run_script(render()["dkg-ceremony-a"], fails=2)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 4)  # two failures, then one create per account
        self.assertEqual(result.stderr.count("failed; retrying in"), 2)
        self.assertIn("2 account(s) created", result.stdout)

    def test_retries_outlast_dirks_generation_timeout(self):
        script = render()["dkg-ceremony-a"]
        attempts = int(re.search(r'-ge (\d+) \]', script).group(1))
        delay = int(re.search(r"sleep (\d+)", script).group(1))
        self.assertGreater(delay, 70)  # each wait, not their sum: an attempt re-locks the peers it reaches
        self.assertGreater(attempts, 2)

    def test_ceremony_gives_up_after_its_last_attempt(self):
        result, calls = self.run_script(render()["dkg-ceremony-a"], fails=100)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 4)
        self.assertIn("attempt 4 failed; giving up", result.stderr)
        self.assertIn("ERROR: failed to create account DistributedWallet/0", result.stdout)

    def test_extraction_retries_a_failed_lookup(self):
        result, calls = self.run_script(render()["extract-dkg-validators-a"], fails=1)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 3)
        self.assertIn("0xab1:", result.stdout)


if __name__ == "__main__":
    unittest.main()
