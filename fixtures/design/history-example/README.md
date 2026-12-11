<!-- SPDX-License-Identifier: Apache-2.0 -->

# History example

Example data — fictional runs for design.

These 24 runs are fictional example data for the history page, the comparison
view, and similar runs shown on a report. They are not measurements and they
are not evidence from a robot. `catalog.json` is the compact list.
`generate.py` rebuilds `runs/` and `index.json` from that list.

## How a run is built

Each run adapts the saved G1 hallway run in `../g1-hallway/`. The generator
keeps that run's `run.json` shape, Run Integrity result, evidence-manifest
format, and observation file, and changes the run id, the times, the trial
name, the verdicts, and the findings. The observation bytes are the hallway
recording, reused as a stand-in file.

Scenario is a second evaluator on the out-and-back runs. The hallway run has
no Scenario result, so that file adapts the system-test evaluator-result
shape. The hallway example runs store Run Integrity only, matching the
example list.

Run Integrity keeps the id `livingproof-run-integrity` from the copied run.
Its title is Run Integrity. Scenario's id and title are `scenario` and
Scenario.

`index.json` is rebuilt from `runs/<id>/` with Results' `rebuild_index`.
The run ids are UUIDv7, so that order is time order.

## Trials

One run is one trial. The trial name is the comparison key. A repeat lives
on that name as a suffix.

| Trial name | Runs |
| --- | --- |
| `unitree-g1-stock-mujoco-out-and-back-10` | 8 |
| `unitree-g1-stock-mujoco-out-and-back-20` | 10 |
| `unitree-g1-stock-mujoco-hallway` | 6 |

In this example, out-and-back-10 passes 6 of 8 runs and out-and-back-20
passes 4 of 10. The dates run from 1 December 2026 through 11 December 2026.
The story around those dates is a gait-controller 2.4.1 change on 5 December
and a 2.4.2 change on 9 December. The results format has no field for a
controller version, so that version is recorded only here. Each run stores
the fictional short commit id from the example list in `provenance.commit`.
The example duration is `provenance.completed_at` minus `started_at`.

A failure reason from the example list is the text of that run's fictional
findings and the Scenario summary. There is no separate reason field.

## Label

The phrase "Example data — fictional runs for design" is this folder's
label. It is the start of every evaluator purpose, and it is repeated on
fictional findings and Scenario summaries. The publisher stored on those
results is "Living Proof Labs (example data)".
