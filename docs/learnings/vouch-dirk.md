# Vouch and Dirk

## Config

- Vouch's static-delay (up to at least 1.14.0-alpha.2) latches: an instance that finds no attestation in the pool after its delay becomes active and never checks again. In run 20261130h the passive Vouch was running before the active one, took over cluster b's attestations for good, and the assertion `passive attests less than the active` failed. The package adds a passive Vouch (no validators of its own, in a Dirk cluster) in a second batch after the other VCs, which orders when services are added, not when Vouch is ready, so the race is rarer, not gone. attestantio/vouch#461 removes the latch; drop the second batch once every Vouch image the package pins includes it.
- Every Vouch instance sharing a Dirk cluster needs static-delay multi-instance. There are no partial account ranges: with the active instance owning its cluster, a range could only restate it.
- Vouch validators come from the Dirk DKG. `shared_utils.has_mnemonic_keys` excludes Vouch participants from the keystore generator, the genesis count and `validator-ranges.yaml`; use it wherever mnemonic key indices are counted.

- Dirk dials its peers when the first DKG request reaches it, one after another, with gRPC's DNS resolver, which also looks up SRV (`_grpclb._tcp.<peer>`) and TXT (`_grpc_config.<peer>`) records. Docker's DNS forwards those to the host's resolver, so on a slow link a peer took about 16 seconds to resolve, and the first `ethdo account create` ran out of ethdo's own 30-second timeout with `DeadlineExceeded`. The DKG scripts now give `account create` a timeout just under Dirk's `process.generation-timeout` (120s in this package, `DIRK_GENERATION_TIMEOUT_SECONDS`) and keep three retries for the whole ceremony, each after a wait 10 seconds longer than that timeout. A failed attempt leaves a generation open on every peer that accepted its `Prepare`, and Dirk answers `in progress` for that account until it expires, so closer retries keep failing (2026-11-30: retries 10 and 20 seconds apart all failed). A deadline during commit can leave shares on the peers that committed; the retry then fails as a duplicate, so start a fresh enclave.

## Strategies

- Vouch ignores unknown `strategies.*` sections, so a misspelled name changes nothing and logs nothing. An unknown `style` falls back to `simple` without a warning. The package checks strategy names and value shapes only.
- Vouch never read `strategies.duties`. The package no longer renders it.
- A bare number for a duration (`timeout: 1800`) is read as nanoseconds, 1.8µs. The package requires a unit (`1800ms`).
- `style: combinedmajority` reads only `combinedmajority.threshold`, not `majority.threshold` (attestantio/vouch#463). Without it Vouch applies no minimum, so the package requires it. Vouch's fix (attestantio/vouch#480) only warns and keeps 0 as the default, so remove that check once every Vouch image the package targets rejects a missing or zero threshold.

## Tracing

- With `tempo` in `additional_services`, Vouch and Dirk trace to `tempo:4317`. The launchers strip `http://` from the Tempo URL because both expect a bare `host:port`.
- In Tempo mTLS mode only Vouch traces. Dirk and the CL clients get no Tempo URL, because they hold no client certificate.
- Query traces on Tempo's port 3200: `/api/search?tags=service.name%3DVouch`.

## Proving Dirk traffic

- The package runs Dirk at debug level, and Dirk logs client names only at trace. Prove that Vouch reached Dirk from Dirk's metrics: `dirk_checker_permissions{client="vouch-client"}` and `dirk_signer_process_requests_total`.
- Released Dirk (1.2.1, 1.3.0-rc.1) exports no `certmanager_*` gauges; Vouch 1.13.1 does. The certmanager test checks Vouch only until a Dirk release adds them.
