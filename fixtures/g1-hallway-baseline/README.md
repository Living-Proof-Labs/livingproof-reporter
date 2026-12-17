<!-- SPDX-License-Identifier: Apache-2.0 -->

# G1 hallway baseline fixture

This results folder is one real, current-format Unitree G1 hallway simulation
run, saved unchanged. It is the fixture for bringing the G1 hallway report back
toward the legacy baseline (issues #38 and #56). It stores what the legacy
G1 hallway report showed, in the current results format, with the real
Scenario and Run Integrity evaluators. It stays apart from `fixtures/design`,
which uses made-up evaluators only.

## Source

- Repository: [Living-Proof-Labs/livingproof-unitree-g1](https://github.com/Living-Proof-Labs/livingproof-unitree-g1)
- Workflow run: Test run [49983262564](https://github.com/Living-Proof-Labs/livingproof-unitree-g1/actions/runs/49983262564) on `main` (push), recorded 2026-12-17 05:25 UTC (4:25 pm AEDT)
- Artifact: `g1-verify-results-49983262564-1` (artifact id 17084306676), zip sha256
  `1fb20953abb380d2ca9ee4c238d9dcf3c22076a4955c4f97c4cb38cc5ba11f29`
- Run `01a28276-26cb-7764-94d5-fb7d5b2908c4`, trial `unitree-g1-stock-mujoco-hallway`, run verdict `PASS`

Every file is the artifact's bytes. Nothing was added, removed or edited.
Each file's sha256 matches the digest `run.json` records for it.

| File | sha256 |
| --- | --- |
| `index.json` | `1350278e434b8bc142bdd8df47f58e3e2cdd1eb6c34ed1ca1ffcf1a2fe3dba00` |
| `runs/01a28276-26cb-7764-94d5-fb7d5b2908c4/run.json` | `0514533549ec1c91daeedf9f1e7da132c1d5898d7f30ccf2e6b9445e18078d2c` |

## Legacy report content and where this run stores it

Legacy baseline: [G1 hallway run 47691149652](https://docs.livingprooflabs.com/verification-reports-action/reports/g1/unitree-g1/stock-mujoco-hallway/runs/47691149652/).

| Legacy report showed | Stored in this run |
| --- | --- |
| Scenario evaluator card | `evaluators/livingproof-scenario/` (Scenario 2.2.7): result, thresholds and path map |
| Run Integrity evaluator card | `evaluators/livingproof-run-integrity/result.json` (Run Integrity 3.1.14) |
| Overall status | `run.json` `verdict` and each evaluator's verdict |
| Trials table with a status per trial | One trial per run: `run.json` `trial.name` and `verdict` |
| Embedded trial video | `video/unitree-g1-stock-mujoco-hallway.webm` (role `video`) |
| MCAP evidence | `observation/observations.mcap` and `observation/sim-observations.mcap` |
| Robot | `provenance.robot.name` (`g1`) |
| Capability and spec | `run.json` `scenario` (`walk-hallway` 0.2.0, with digest), plus `scenario/parameters.json` and `scenario/description.json` |
| Environment | `run.json` `world` (`hallway-open` 0.2.0, with digest), plus `world/world.json` |
| CI run link | `provenance.ci_run_url`, and `provenance.commit` |
| Verifier and simulator | `provenance.verifier_version`, `provenance.image`, `provenance.simulator` |

## Not stored in the current format

These legacy values have no field in the current results format, so this run
does not have them and the reporter must not show them:

- The robot variant and version (legacy `unitree-g1/stock@1.1.1`). Only the robot name `g1` is stored.
- The spec repository tag and revision (legacy `v2.3.0 revision 0.1.0`). The scenario id, version and digest replace them.
- The "Pinned inputs" list with a resolved or verified status per pin. There is no pins check in this run. The verifier, image and simulator versions are in provenance.
- The legacy assessment policy, grade revision, aggregation and bundle schema. They belonged to the old report format.
- More than one trial per run. A current run is one trial; repeats are separate runs.

This run passes. The legacy run failed (lateral limit and wall contact). A real
failing current-format run is still needed to show why a robot failed (#39).
`fixtures/scenario` holds an older real failing run for the Scenario view.
