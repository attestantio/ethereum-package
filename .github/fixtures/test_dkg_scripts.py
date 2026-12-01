"""Renders the DKG scripts from src/dirk/dkg.star and runs them against a fake ethdo. The script
lists are plain Starlark that Python also runs, so the modules execute here with their imports
stubbed; dirk_launcher.star is the real file. Run: python3 -m unittest discover -s .github/fixtures"""

import pathlib
import re
import shutil
import subprocess
import tempfile
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]

# Fails the calls whose 1-based numbers are listed in FAIL_CALLS; `account info` prints a key.
ETHDO = """#!/bin/sh
n=$(( $(cat "$STUB_DIR/count" 2>/dev/null || echo 0) + 1 ))
echo $n > "$STUB_DIR/count"
echo "$*" >> "$STUB_DIR/calls"
for f in $FAIL_CALLS; do
  if [ "$f" = "$n" ]; then echo "rpc error: code = DeadlineExceeded" >&2; exit 1; fi
done
case "$2" in
  info) echo "Composite public key: 0xab$n" ;;
esac
"""


def load(path, imports, **predeclared):
    module = {"import_module": imports.__getitem__, **predeclared}
    exec((ROOT / path).read_text(), module)
    return module


def dirk_launcher():
    shared_utils = types.SimpleNamespace(new_port_spec=lambda *a, **kw: a, TCP_PROTOCOL="TCP", HTTP_APPLICATION_PROTOCOL="http")
    return load("src/dirk/dirk_launcher.star", {
        "../shared_utils/shared_utils.star": shared_utils,
        "../package_io/constants.star": types.SimpleNamespace(),
        "./certs.star": types.SimpleNamespace(),
    }, struct=types.SimpleNamespace)


def render():
    """Each run_sh call's keyword arguments, keyed by its name."""
    calls = {}

    def run_sh(name, **kw):
        calls[name] = kw
        return types.SimpleNamespace(files_artifacts=["validators"])

    launcher = dirk_launcher()
    module = load("src/dirk/dkg.star", {
        "../package_io/constants.star": types.SimpleNamespace(
            DIRK_WALLET_NAME="DistributedWallet", DEFAULT_ETHDO_IMAGE="ethdo", VALIDATING_REWARDS_ACCOUNT="0x" + "11" * 20),
        "../package_io/dirk_clusters.star": types.SimpleNamespace(artifact_suffix=lambda cluster: "-" + cluster),
        "./dirk_launcher.star": types.SimpleNamespace(**{k: v for k, v in launcher.items() if k.isupper()}),
    }, StoreSpec=lambda **kw: kw)
    plan = types.SimpleNamespace(run_sh=run_sh)
    certs = types.SimpleNamespace(ethdo_certs="certs")
    module["run_dkg_ceremony"](plan, ["dirk-a-1"], certs, 2, 2, 3, 0, "a")
    module["extract_dkg_validators_file"](plan, ["dirk-a-1"], certs, 2, 0, "a")
    return calls, launcher


class DkgScriptsTest(unittest.TestCase):
    def run_script(self, script, fail_calls):
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="dkg-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "ethdo").write_text(ETHDO)
        (tmp / "ethdo").chmod(0o755)
        script = re.sub(r"sleep \d+", "sleep 0", script)
        script = script.replace("/app/ethdo", str(tmp / "ethdo")).replace("/out", str(tmp / "out")).replace("/tmp/info", str(tmp / "info"))
        result = subprocess.run(["sh", "-c", script], env={"STUB_DIR": str(tmp), "FAIL_CALLS": fail_calls, "PATH": "/usr/bin:/bin"},
                                capture_output=True, text=True, timeout=60)
        calls = (tmp / "calls").read_text().splitlines() if (tmp / "calls").exists() else []
        return result, calls

    def test_ceremony_retries_a_failed_create_and_creates_every_account(self):
        result, calls = self.run_script(render()[0]["dkg-ceremony-a"]["run"], "1 2")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 4)  # two failures, then one create per account
        self.assertIn("2 account(s) created", result.stdout)

    def test_retries_are_one_budget_for_the_whole_ceremony(self):
        # Two failures on the first account and two on the second exceed the three retries.
        result, calls = self.run_script(render()[0]["dkg-ceremony-a"]["run"], "1 2 4 5")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 5)
        self.assertIn("no retries left", result.stderr)
        self.assertIn("ERROR: failed to create account DistributedWallet/1", result.stdout)

    def test_extraction_retries_a_failed_lookup(self):
        result, calls = self.run_script(render()[0]["extract-dkg-validators-a"]["run"], "1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(calls), 3)
        self.assertIn("Account 0: 0xab2", result.stdout)

    def test_create_timeout_and_retry_wait_bracket_dirks_generation_timeout(self):
        calls, launcher = render()
        timeout = launcher["DIRK_GENERATION_TIMEOUT_SECONDS"]
        self.assertIn("generation-timeout: {{ .GenerationTimeout }}s", launcher["DIRK_CONFIG_TEMPLATE"])
        # The template data binds the placeholder to the constant the retries use.
        self.assertIn('"GenerationTimeout": DIRK_GENERATION_TIMEOUT_SECONDS', (ROOT / "src/dirk/dirk_launcher.star").read_text())
        script = calls["dkg-ceremony-a"]["run"]
        ethdo_timeout = int(re.search(r"--timeout=(\d+)s", script).group(1))
        delay = int(re.search(r"sleep (\d+)", script).group(1))
        self.assertLess(ethdo_timeout, timeout)  # no generation expires mid-attempt
        self.assertGreater(delay, timeout)  # a retry starts after every lock from the last attempt

    def test_waits_cover_the_retry_budget(self):
        calls, _ = render()
        self.assertEqual(calls["dkg-ceremony-a"]["wait"], f"{300 + 3 * (110 + 130)}s")
        self.assertEqual(calls["extract-dkg-validators-a"]["wait"], f"{300 + 3 * (30 + 10)}s")


if __name__ == "__main__":
    unittest.main()
