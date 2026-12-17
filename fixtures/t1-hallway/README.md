<!-- SPDX-License-Identifier: Apache-2.0 -->

# Booster T1 hallway fixture

This results folder is one real, current-format Booster T1 hallway simulation
run in MuJoCo, saved unchanged. It shows that the Booster T1's hallway report
renders the way the G1's does (`fixtures/g1-hallway-baseline`), with the
real Scenario and Run Integrity evaluators. It stays apart from
`fixtures/design`, which uses made-up evaluators only.

## Source

- Repository: [Living-Proof-Labs/livingproof-booster-t1](https://github.com/Living-Proof-Labs/livingproof-booster-t1)
- Workflow run: Test run [50103239029](https://github.com/Living-Proof-Labs/livingproof-booster-t1/actions/runs/50103239029) on `main` (push), recorded 2026-12-17 16:38 UTC (18 Dec 2026, 3:38 am AEDT)
- Artifact: `t1-verify-results-50103239029-1` (artifact id 17138968513), zip sha256
  `30bee3bce6be6c0327d6161ec54834f3bc956a180ab799b35719f5332e97838f`
- Run `01a284de-7b1b-73a6-b693-f17aa043cf46`, trial `booster-t1-playground-mujoco-hallway`, run verdict `PASS`
- Evaluators: Run Integrity 3.1.19 and Scenario 2.2.8. Simulator: livingproof-sim-mujoco 9.3.8, image 17.2.0, verifier 20.8.1.

Every file is the artifact's bytes. Nothing was added, removed or edited.
Each file's sha256 matches the digest `run.json` records for it.

| File | sha256 |
| --- | --- |
| `index.json` | `cd85e107742b5be3aa44d64885269774c7f0b4ae70122d0132c3613c90024edb` |
| `runs/01a284de-7b1b-73a6-b693-f17aa043cf46/run.json` | `33ebf08d6306e750a13e396e0702459621eece5c4df413dddab9b6626bac8cbd` |

It stores the same things as the G1 baseline: both evaluator results, the
Scenario path map and thresholds, the trial video, both MCAPs, the scenario
and world descriptions, the robot name (`t1`) and the CI run link.
