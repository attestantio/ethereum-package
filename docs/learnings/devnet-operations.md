# Devnet operations

## Finality

Justification is skipped while `current_epoch <= 1`. Epoch 2 is the first that can be justified, and the first finality lands at the epoch 4 boundary: about 26 minutes at 12s slots, 13 at 6s. A chain with no finality before epoch 5 is normal; investigate after that.

## Vouch signing

- Vouch at info level logs no per-duty results. Prove signing from its metrics, for example `vouch_attestation_process_requests_total{result="succeeded"}` and `vouch_beaconblockproposal_process_requests_total`.
- `BLOCK_ERROR_ALREADY_KNOWN` in Vouch logs is normal. The multinode submitter sends every block to all beacon nodes, and some already have it from gossip.
- Static-delay multi-instance with equal attester delays lets the same instance win every race. Give active and passive instances different delays.
- Lodestar rejects `prepareBeaconProposer` after Gloas with 410. Vouch 1.14.0-alpha.2 logs one "Failed to update proposal preparations" error per epoch, and blocks still land.
- Envelope submissions fail with `BlockRootUnknown` on beacon nodes that have not seen the block yet, and the multinode submitter reaches the others. It is benign only while the next block still builds on the payload.
- Proposals Vouch takes from a Lighthouse beacon node can carry Lighthouse's default graffiti.

## Host sleep

A host that sleeps pauses the Docker VM: the chain stops and the clock moves on. In one 23-hour enclave the VM paused 20 times for 3 to 34 minutes. Prysm, Lighthouse and Teku caught up. Lodestar v1.50.0 and Nimbus v26.10.1 fell behind for good (and their ELs, Erigon v3.8.0 and Besu 26.10.0, stopped), and `devnet-health.sh` reported them as diverged. Keep the host awake during a run and do not judge an enclave that paused. `caffeinate -dimsu` blocks system sleep only on AC power: on 2026-11-30 a laptop on battery slept 52 minutes when its lid closed, 3 minutes after the launch returned, and Lodestar never recovered. Stay on AC power with the lid open. On macOS the doctor and `devnet-health.sh` read `pmset -g log` and report a logged sleep whose wake came after genesis.

## Assertoor

- `stability-check` can fail with "context canceled" on a healthy chain; it is an Assertoor timeout.
- `block-proposal-check` is the reliable way to confirm every client pair proposed.
- Confirm finality directly: `curl <beacon>/eth/v1/beacon/states/head/finality_checkpoints`.

## Local images

Kurtosis uses locally tagged images without a registry, but contacts the registry for every digest-pinned image even when it is present, so a slow link fails the launch; `localize-images.sh` in the verify skill swaps the args file's pins for local tags. The arm64 override for amd64-only Vouch and Dirk images is in `.agents/skills/verify-ethereum-package/fixtures/README.md`; the registry workaround for digest-only fixtures is in `.agents/skills/verify-ethereum-package/fixtures/vouch-dirk-certmanager.md`.
