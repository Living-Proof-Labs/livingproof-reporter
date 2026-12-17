<!-- SPDX-License-Identifier: Apache-2.0 -->

# G1 hallway, deliberate failure (tightened exit-crossing limit)

**This run fails on purpose.** It is a real G1 hallway simulation run, recorded
in CI and kept unchanged. The robot walked normally, but the Scenario
evaluator was given a tighter exit-crossing time limit than the scenario's
real one, so its "Reaches the exit in time" check failed. It is a test fixture
for showing why a robot failed (issue #39). It is not evidence that the G1
fails the hallway.

## The threshold change

- Scenario check: `hallway-exit-reached` (exit-crossing time).
- Real limit from the `walk-hallway` 0.2.0 scenario: 27 s (2 × 5.5 m ÷ 0.5 m/s + 5 s).
- Limit used for this run: **8 s**. It was passed to the Scenario evaluator as
  explicit thresholds (`--thresholds`):
  `{"time_limit": 8.0, "lateral_limit": 0.49, "half_width": 0.75, "fall_height": 0.5}`.
  The other three limits are the scenario's own values.
- The robot crossed the exit at 9.50 s, so the check failed: `exit at 9.50 s > 8.00 s`.
  The other three checks passed. Run Integrity passed.
- The run's stored `thresholds.json` records the 8 s limit. The scenario files the
  run stores (`scenario/parameters.json` and `scenario/description.json`) are the
  installed catalog's unchanged copies, so they still say 27 s.

## Source

- Repository: [Living-Proof-Labs/verification-report-template](https://github.com/Living-Proof-Labs/verification-report-template),
  branch `art/deliberate-failure-g1-hallway`. On that branch, only the verifier
  config changed: the trial name `g1-mujoco-deliberate-failure`, a `thresholds` file,
  and a Scenario evaluator descriptor that passes the file on.
- Workflow run: [Verify and report 50089437335](https://github.com/Living-Proof-Labs/verification-report-template/actions/runs/50089437335),
  started by `workflow_dispatch` with `publish-pages` false on 18 Dec 2026 at 2:33 am AEDT.
  It ran on a non-default branch, so nothing was published to Pages. The template's
  published reports load only default-branch runs, so they never include it.
- Artifact: `livingproof-results-01a284a3-5870-749e-b0c2-7b838763a804-r1`
  (artifact id 17134051964), zip sha256
  `7ce265e1ac9b3f1eb300f3072082d78ae1be792a9f88967c888b538bb9829669`.
- Run `01a284a3-5870-749e-b0c2-7b838763a804`, run verdict `FAIL`. Robot, simulator
  and evaluators are the template's usual ones: unitree-g1 5.0.12,
  livingproof-sim-mujoco 9.3.7 with the playground configuration, Run Integrity
  3.1.14 and Scenario 2.2.7.

Every file is the artifact's bytes, and each one matches the digest `run.json` records.

| File | sha256 |
| --- | --- |
| `index.json` | `0a0b2969fe130a13038a621184d25afb4297ba6a66612b18b1bd18b6d72fb438` |
| `runs/01a284a3-5870-749e-b0c2-7b838763a804/run.json` | `74e5de32ee9df1c270561edcc8717ecb8dc4bb7bde2084a7a3876569ef37a790` |
