<!-- SPDX-License-Identifier: Apache-2.0 -->

# Scenario gallery fixture

These two runs are real saved Unitree G1 hallway simulation runs evaluated by `livingproof-evaluator-scenario` (`2.1.0`):

- `01a1ce2b-1b70-7000-8000-000000000001` (`FAIL`, `2026-11-12T05:11:34Z`): Unitree G1 stock hallway simulation run `walk-hallway-unitree-g1-stock-20261112T051134Z` (GitHub Actions run `43159586597`, trial `stock-seed-01`), recorded in MuJoCo `3.17.0`. Scenario flags lateral deviation (`0.60 m > 0.49 m` at `10.46 s`) and wall contact (`0.05 m` at `10.54 s`) while crossing the exit (`11.46 s`) and staying upright, and attaches `evaluators/livingproof-scenario/output/stock-seed-01-path-map.svg`.
- `01a27235-4a0f-7556-809c-1724fec4a7ab` (`PASS`, `2026-12-14T01:40:24Z`): Unitree G1 stock hallway simulation run from [Living-Proof-Labs/livingproof-unitree-g1](https://github.com/Living-Proof-Labs/livingproof-unitree-g1) workflow run [49193088046](https://github.com/Living-Proof-Labs/livingproof-unitree-g1/actions/runs/49193088046) (`unitree-g1-stock-mujoco-hallway`), recorded in MuJoCo `9.2.1`. All four Scenario checks pass (`5.32 s` exit, `0.09 m` max lateral offset, no wall contact, `0.71 m` min base height), and Scenario attaches `evaluators/livingproof-scenario/output/path-map.svg`.

Both runs conform to `livingproof-results` (`livingproof-run-result/2.0.0`) and `livingproof-evaluator-result/1.1.0`, and demonstrate Scenario's own evaluator view and static printable output in the documentation gallery. They stay separate from `fixtures/design` (fictional design examples) and `fixtures/system-test`.
