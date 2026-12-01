---
name: verify-ethereum-package
description: Prove that an ethereum-package fixture or devnet layout launches and behaves as claimed, by running it as a Kurtosis enclave and capturing setup records, health and fixture assertions. Use after changing package code or a fixture, when asked to validate a change on a Kurtosis devnet, or when another verification skill (such as a client's verify skill) needs a proven network.
---

# Verify ethereum-package

The package's user surface is a YAML args file passed to `kurtosis run`, the enclave it creates, and the networks' APIs. Verification means launching a fixture from this checkout, proving the deployed setup matches the args file, proving the chain is healthy on every client, and running the fixture's own assertions.

Launch mechanics (config fields, `kurtosis` commands, images) are in the upstream `kurtosis-ethereum` skill in this repo (`.agents/skills/kurtosis-ethereum`). This skill adds ownership, readiness, proof and evidence. Pick the fixture from [`fixtures/README.md`](fixtures/README.md) first; every check maps to a recipe there.

Scripts below are relative to `.agents/skills/verify-ethereum-package/scripts/` and run from the repo root. They need bash 4.4 or newer, `git`, `jq`, `curl`, `shasum`, `docker`, `kurtosis` and `uv`; the Freshness step also needs `gh` for a GitHub token.

## Launch

1. **Run directory.** `run_dir="$(new-run.sh <fixture>)" && run="$(basename "$run_dir")" && enclave="$run"`, as its own command; go on only if it succeeded. The enclave takes the run's name. It creates `<fixture>-<yyyymmdd><letter>` under `${VERIFY_EVIDENCE_DIR:-$HOME/ValidationReviews}` with the first free letter. Never write into a directory you did not create. Evidence lives there, outside every repo.
2. **Inventory.** Save `kurtosis enclave ls` to `$run_dir/enclaves-before.txt`. Every enclave listed there belongs to someone else. The enclave name for this run must not appear in it.
   - **OTel log stack.** The upstream `kurtosis-ethereum` skill starts it with `kurtosis otel start` so logs outlive the enclave. That command restarts the shared Kurtosis engine, so run it only when `enclaves-before.txt` lists no running enclave and `docker ps` shows no `kurtosis-otel-collector`. Otherwise skip it; `launch.log` and `kurtosis service logs` remain the evidence. `setup-before.sh` records whether the stack is running.
3. **Mode and freshness.** Pick the mode, then run the Freshness step from [`fixtures/README.md`](fixtures/README.md#common-steps) on the committed fixture.
   - **Pinned** proves the fixture itself: its pinned images, reproducibly. Use it for a fixture's signed-off proof run.
   - **Latest** runs today's builds of every client whose pin is stale, from the committed fixture's source. Use it when the network serves another check, such as a client change under `verify-vouch`. Its result says nothing about the pins.
4. **Args file.** In pinned mode, launch the committed fixture; in latest mode, launch the copy the Freshness step wrote. On an arm64 host with amd64-only images, or when another enclave holds the fixture's published host ports, follow the matching override in [`fixtures/README.md`](fixtures/README.md); it writes `$run_dir/args.yaml`, and you launch that copy. On a slow registry, the Slow registry step there writes `$run_dir/localized.yaml` from whichever file you would launch; launch that one, and pass it to `setup-before.sh`.
5. **Setup before.** Run `setup-before.sh <args-file you will launch> "$run_dir"`. It embeds `freshness.txt`. Replace its Topology placeholder with the participants, client per role, validator split and any Vouch/Dirk layout.
6. **Keep the host awake.** A sleeping host pauses the Docker VM and the chain with it, and some clients never catch up. On macOS, start `caffeinate -dimsu &` for the run and stop it after cleanup; `-s` blocks system sleep only on AC power, and closing a laptop's lid on battery sleeps it regardless, so stay on AC with the lid open. On other hosts, disable suspend for the run. On macOS, the doctor and `devnet-health.sh` read `pmset -g log` and report a logged sleep whose wake came after genesis, including one that began before it.
7. **Run.** `kurtosis run . --enclave "$enclave" --args-file <args-file> > "$run_dir/launch.log" 2>&1; echo $? > "$run_dir/launch.exit"`. A launch takes 4 to 15 minutes, mostly image pulls. Genesis is set during the launch, so the chain may already be running when it returns. Record the full UUID from `kurtosis enclave inspect --full-uuids "$enclave"` in `$run_dir/resources.md` straight away, even if the run failed part-way. A failed `inspect` does not prove the enclave is absent.
8. **Ready.** The fixture file's `Ready when:` line holds. Ready means usable: running containers or a sync flag are not enough.

`launch.log` contains the network's prefunded private keys. Keep it in the run directory and redact it before sharing. `kurtosis run --dry-run` can still create an enclave; record and clean it like any other.

## Doctor

```bash
.agents/skills/verify-ethereum-package/scripts/doctor.sh "$enclave"
```

Read-only. Checks the enclave is running, every `el-`, `cl-`, `vc-` and `dirk-` container and `tempo` is running, and every beacon node's head is within 2 slots of the wall clock. It also prints genesis time and the wall-clock epoch; pass the recipe's health epoch as a second argument to print when it starts. The first fork scheduled after genesis gets a line too, INFO while it is ahead and WARN once it has passed; run the doctor right after the launch, so that line says whether the run crossed the fork live. On macOS it also fails when the power log shows the host slept after genesis: the Docker VM paused with it. Exit 0 means worth driving. Run it first, and again whenever something looks off.

For chain health beyond the head, run `devnet-health.sh "$enclave" <health epoch>`. The health epoch is required: finality is judged from it and justification from the epoch before. It checks peers (a lone beacon node has none by design), head progress against the wall clock, block-root agreement across every client, justification and finality, missed slots and that no EL is more than 5 blocks behind the highest. Exit 0 is healthy, 1 is no healthy majority chain, 3 is a client or its EL off the chain, stalled or not finalizing while the majority is healthy, 4 is healthy so far but before the health epoch (a smoke result, not proof), and 2 means the check could not run, including when `kurtosis enclave inspect` itself failed, which does not prove the enclave is absent, and `RESULT: PAUSED` when the host slept after genesis. A healthy majority does not verify a diverged client: record each one.

## Drive

Each fixture file names its assertions. Most are `.github/tests/assert-<fixture>.sh "$enclave"`. Resolve every endpoint from the live enclave:

```bash
beacon="$(kurtosis port print "$enclave" cl-1-<cl>-<el> http)"
kurtosis service logs -a "$enclave" <service> --match '<text>'
```

Use `kurtosis port print` for ports; the inspect table's metrics column also holds `http://` URLs and parses to the wrong port.

## Evidence

Everything goes in `$run_dir`: `SETUP-before.md`, `launch.log`, assertion and health output, `SETUP-after.md` and `REPORT.md`.

- **Setup after.** Before cleanup, run `setup-after.sh "$enclave" "$run_dir"`, then fill its Differences section by comparing it with `SETUP-before.md`.
- **Report.** `REPORT.md` lists each criterion with pass, fail or blocked, and the file that proves it. A criterion whose precondition never happened is blocked; never substitute a weaker check.
- **Failures.** Save logs, configs and chain state before changing anything. Classify each failure as infrastructure, client compatibility, test error or package regression, and say which in the report.
- **Review page.** Run `review-page.sh "$run_dir"` after any change to the three Markdown files. It builds and opens `$run_dir/index.html`, which shows them together with the sign-off status from `$run_dir/signoff.md`. The human reviewer writes `signoff.md` (one line: who, when) after reading the page; the skill never writes it. Point reviewers at that page.

## Cleanup

Remove only what this run created, by the full ID in `resources.md`: `kurtosis enclave rm -f <full-uuid>` for the enclave, `docker rmi <image-id>` for each image `build-arm64.sh` built, and `docker rmi <tag>` for each tag `localize-images.sh` added, which removes the tag and keeps the image. Never use `kurtosis clean`, `kurtosis otel stop`, Docker prune or name-prefix deletion; they reach resources other runs own, and the OTel stack is shared. Mark removed IDs in `resources.md`. The run directory stays.

## Helpers

Every script prints its usage and exits 2 on wrong arguments or an unknown enclave. `lib.sh` holds shared service discovery and is sourced, not run.
