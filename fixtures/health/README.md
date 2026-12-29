<!-- SPDX-License-Identifier: Apache-2.0 -->

# Health fixture

This results folder holds two real qualification runs from the `livingproof:17.9.23` stack, saved unchanged, each with the advisory Health evaluator (`livingproof-evaluator-health` 2.3.18). It shows the Health panel: the Robot health trial summary, the structured `upright` value (peak tilt across the trial and final tilt at the end of the trial, minimum and final base height), `contacts`, and host vitals.

## Source

- Published reports: [release qualification reports](https://docs.livingprooflabs.com/release-qualification/docs/reports/)
- Run `01a2c2e9-366c-7664-83bc-333c379b46a3`, trial `walk-hallway-watertight-doorway-playground-booster-t1-hfb80d0df`, run verdict `FAIL` (Booster T1 fell; `upright` attention, peak tilt 100.9°)
- Run `01a2c2e8-af37-7728-a32f-2a6154289f05`, trial `walk-hallway-playground-unitree-g1-mujoco`, run verdict `PASS` (Unitree G1; `upright` nominal, peak tilt 6.157° across the trial, 2.639° at the end)
- Evaluators: Run Integrity, Scenario, Health (advisory), and AI Agent (instructional). Simulator: MuJoCo.

Every file is the published run's bytes, except that the large `health-snapshots.json` output (about 5-8 MB per run, the raw per-sample snapshots) is left out and its entry removed from each `run.json`, to keep the fixture in line with the size of the other gallery fixtures. The Health panel reads `health.json`, which is unchanged. `index.json` is the published qualification index restricted to these two runs.
