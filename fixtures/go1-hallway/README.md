<!-- SPDX-License-Identifier: Apache-2.0 -->

# Unitree Go1 hallway fixture

This results folder is one real, current-format Unitree Go1 hallway simulation
run in MuJoCo, saved unchanged. It shows that the Unitree Go1's hallway report
renders the way the G1's does (`fixtures/g1-hallway-baseline`), with the
real Scenario and Run Integrity evaluators. It stays apart from
`fixtures/design`, which uses made-up evaluators only.

## Source

- Repository: [Living-Proof-Labs/livingproof-unitree-go1](https://github.com/Living-Proof-Labs/livingproof-unitree-go1)
- Workflow run: Test run [50087047338](https://github.com/Living-Proof-Labs/livingproof-unitree-go1/actions/runs/50087047338) on `main` (push), recorded 2026-12-17 15:22 UTC (18 Dec 2026, 2:22 am AEDT)
- Artifact: `go1-verify-results-50087047338-1` (artifact id 17132251035), zip sha256
  `a6ab5b1b45d3b4365f4f454e6722741b24c266ea4030c9da124baa521c89bcae`
- Run `01a28499-5048-7058-a4d4-d3a96d8e0ae6`, trial `unitree-go1-playground-mujoco-hallway`, run verdict `PASS`
- Evaluators: Run Integrity 3.1.17 and Scenario 2.2.7. Simulator: livingproof-sim-mujoco 9.3.7, image 17.1.3, verifier 20.8.1.

Every file is the artifact's bytes. Nothing was added, removed or edited.
Each file's sha256 matches the digest `run.json` records for it.

| File | sha256 |
| --- | --- |
| `index.json` | `900d89857cbbdedfd06caedbd6a4bbf077c132be87c42749ace75c39984f3dfc` |
| `runs/01a28499-5048-7058-a4d4-d3a96d8e0ae6/run.json` | `c04b7fc5316258f261050c15b1c5ab04e54652f03918023f3831471bb9aa6846` |

It stores the same things as the G1 baseline: both evaluator results, the
Scenario path map and thresholds, the trial video, both MCAPs, the scenario
and world descriptions, the robot name (`go1`) and the CI run link.
