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
`g1-hallway/` started as that zip's `index.json` and
`runs/01a25f2c-0fd3-7286-9922-c10e236e02be/`. The trial name is
`unitree-g1-stock-mujoco-hallway`. The run verdict is `INCONCLUSIVE`.

The saved evaluator result was a real evaluator's, and design fixtures use
made-up evaluators only. So that one file was replaced. The folder now holds
one fictional result, `example-clearance-check` (Example Clearance Check),
written by `history-example/generate.py --g1-hallway`, and `run.json` lists it
instead. The evidence manifest, the observation file, the provenance, the run
id, and `index.json` are still the saved bytes. The replaced result file's
digest is kept here for reference to the artifact:
`e64acda7376af19c6709b349f0b437128e384aff11fa5ad835424bcc4465b74c`.

| File | sha256 |
| --- | --- |
| `index.json` | `1d2aeb93f31b780f06c5639c7e6d9484fe6f2f885310fdafcbd754c5c7ed8e80` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/run.json` | `7180084ac903faf41c47349bc5029fbb491a980b07a10419fbe79db3863cd783` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/evaluators/example-clearance-check/result.json` | `2479acf68334f757f9e5c5affe92581f4ee46c2abe5d10a403c534a42df0055f` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/evidence-manifest/manifest.json` | `600c923f7a9809ec6afc3e371579adf85a979abe888a940d999204957ccf3c86` |
| `runs/01a25f2c-0fd3-7286-9922-c10e236e02be/observation/observations.mcap` | `cedcc48bd89ea530c39762248dab5c204878b00b77db0141771e1b11bd5cff5a` |

The run was moved to the `livingproof-results` 4.0.0 layout: the files left
`trials/<trial>/` for their default folders, the result became
`evaluators/<id>/result.json`, and `run.json` gained each file's title,
description, size and producer and the evaluator's title. File bytes other
than `run.json` are unchanged.

## History example

`history-example/` is fictional example data for history, comparison, and
similar-runs design. It is labelled "Example data — fictional runs for
design". `history-example/README.md` records the trial names.
`history-example/generate.py` rebuilds the runs from
`history-example/catalog.json` by adapting the G1 hallway run.

## World-grouped history

`world-grouping/` is fictional example data for multi-world Run history and
printable index previews. It holds 13 fictional runs across 7 scenarios in
two named worlds (`hallway-corner`, `hallway-open`) plus one scenario with
no world recorded, using the same made-up evaluators as `history-example/`.
`world-grouping/generate.py` rebuilds the fixture from scratch.
