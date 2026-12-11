<!-- SPDX-License-Identifier: Apache-2.0 -->

# Design fixtures

These folders are results used to design the viewer. They stay apart from
`fixtures/system-test` and `fixtures/local`.

## G1 hallway

`g1-hallway/` is the saved results folder from
[Living-Proof-Labs/livingproof-unitree-g1](https://github.com/Living-Proof-Labs/livingproof-unitree-g1),
workflow artifact `g1-verify-results-48509567216-1` (artifact id 16385128639).
That artifact is from Test run
[48509567216](https://github.com/Living-Proof-Labs/livingproof-unitree-g1/actions/runs/48509567216)
on `main`, recorded 2026-12-10.

The zip of that artifact has sha256
`77e5736466bfe2e37b47e6655d31a1c16cebb1d48726fe515b2f5d71ff233484`.
`g1-hallway/` is that zip's `index.json` and
`runs/01a25f2c-0fd3-7286-9922-c10e236e02be/`, copied byte for byte. The trial
name is `unitree-g1-stock-mujoco-hallway`. The run verdict is `INCONCLUSIVE`.
The only evaluator result in the folder is `livingproof-run-integrity`
(Run Integrity). There is no Scenario evaluator result in this saved folder.

| File | sha256 |
| --- | --- |
| `index.json` | `1d2aeb93f31b780f06c5639c7e6d9484fe6f2f885310fdafcbd754c5c7ed8e80` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/run.json` | `524234a454400dbaf169918f9d811d2555785fb090f62bc0f9d757e95ec87ae2` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/evaluators/livingproof-run-integrity/unitree-g1-stock-mujoco-hallway.json` | `e64acda7376af19c6709b349f0b437128e384aff11fa5ad835424bcc4465b74c` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/trials/unitree-g1-stock-mujoco-hallway/evidence-manifest/manifest.json` | `600c923f7a9809ec6afc3e371579adf85a979abe888a940d999204957ccf3c86` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/trials/unitree-g1-stock-mujoco-hallway/observation/observations.mcap` | `cedcc48bd89ea530c39762248dab5c204878b00b77db0141771e1b11bd5cff5a` |

## History example

`history-example/` is fictional example data for history, comparison, and
similar-runs design. It is labelled "Example data — fictional runs for
design". `history-example/README.md` records the trial names.
`history-example/generate.py` rebuilds the runs from
`history-example/catalog.json` by adapting the G1 hallway run.
