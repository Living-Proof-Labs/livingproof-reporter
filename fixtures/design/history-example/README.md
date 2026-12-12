<!-- SPDX-License-Identifier: Apache-2.0 -->

# History example

Example data — fictional runs for design.

These 24 runs are fictional example data for the history page, the comparison
view, and similar runs shown on a report. They are not measurements and they
are not evidence from a robot. `catalog.json` is the compact list.
`generate.py` rebuilds `runs/` and `index.json` from that list.

## How a run is built

Each run adapts the saved G1 hallway run in `../g1-hallway/`. The generator
keeps that run's `run.json` shape, evidence-manifest format, and observation
file, and changes the run id, the times, the trial name, the verdicts, and the
evaluator results. The observation bytes are the hallway recording, reused as
a stand-in file.

Each run also stores a small made-up trial file, `trials/<name>/trial.json`,
and its evidence manifest carries a `trial` record (name, path, outcome and
digest), so the run page shows its Run details card. The outcome follows the
run's stored reason: `goal_reached` for a pass, `left_lane`, `time_limit` or
`fell` for a failure, and `stopped` for the inconclusive hallway runs. These
outcomes are fictional too.

## Example evaluators

The evaluators are made up. None of them is a real evaluator, and their
results do not speak for one. They are defined in `example_evaluators.py`, and
each result is a `livingproof-evaluator-result/2.0.0` result with a
descriptor and no payload. Each has its own checks, settings, findings and
icon.

| Id | Title | Looks at |
| --- | --- | --- |
| `example-path-check` | Example Path Check | Whether the robot stayed in its lane |
| `example-timing-check` | Example Timing Check | Whether the walk finished in its allowance |
| `example-clearance-check` | Example Clearance Check | Whether the robot kept clear of the post |

An out-and-back run stores all three. A failing run's reason decides which
one reports the findings: "drifted out of lane" is the path check, "exceeded
time limit" is the timing check, and "fell at turnaround" is the clearance
check. The other two are satisfied with no findings. A hallway run stores the
clearance check only, with an inconclusive outcome and checks it could not
make, because that run ended after a second or two. So every outcome
appears: satisfied, not satisfied, and inconclusive.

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
findings. There is no separate reason field.

## Label

The phrase "Example data — fictional runs for design" is this folder's
label. It is the start of every evaluator purpose, and it is repeated on
fictional findings. The publisher stored on those
results is "Living Proof Labs (example data)".

## Sample screencast

One run, `01a261fe-6640-7237-8288-1584d8c4fa28` (an out-and-back-20 run on
10 December 2026), stores a sample trial screencast, so the run page can show
its player. The file is `media/unitree-g1-stock-mujoco-out-and-back-20.webm`:
6 seconds of VP9 in WebM at 640×480, about 22 KB. It is an animated scene
made by `make_video.sh` with ffmpeg: a dot walking out and back along a lane,
with "EXAMPLE DATA" written on it. Nothing was simulated or recorded.

It is stored the way Results' default layout stores a `video` file:
`trials/<trial name>/video/<trial name>.webm`, role `video`, media type
`video/webm`, with its sha256 in `run.json`. `generate.py` adds it to the runs
the catalog marks `"video": true`. The expected shape follows
livingproof-sim-mujoco#396 and livingproof-verifier#66, which are still in
progress.

