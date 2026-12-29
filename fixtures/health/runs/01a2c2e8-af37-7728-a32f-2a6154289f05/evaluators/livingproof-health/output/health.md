# Health Observations

Advisory observations from recorded telemetry streams. Health does not grade the run or establish physical robot health.

## Trial 1: walk-hallway-playground-unitree-g1-mujoco

- **Source:** Simulator (/sim/observation, MuJoCo)
- **Fall-height threshold:** `fall_base_height` = 0.5 m (`manifest.parameters.fall_base_height`)

[Recorded health timeline for trial 1](health-timeline-trial-1.svg). See evaluator Outputs for the chart.

| Metric | Status | Value | Time | Notes |
| --- | --- | --- | --- | --- |
| Minimum base height | recorded | 0.70886 m | 8.86 s | Above fall_base_height threshold (0.5 m) |
| Minimum upright cosine | recorded | 0.99423 | 8.86 s | Corresponds to 6.16 deg tilt |
| Peak body tilt | recorded | 6.16 deg | 8.86 s | Upright cosine 0.9942 |
| Peak gyro rate | recorded | 1.869 rad/s | 8.9 s | 3-axis angular velocity norm |
| Peak linear velocity | recorded | 0.8928 m/s | 8.78 s | 3-axis local linear velocity norm |
| Peak joint velocity | recorded | 11.7702 rad/s | 7.46 s | Joint: left_ankle_pitch_joint |
| Peak actuator tracking error | recorded | 0.8106 rad | 2.16 s | Joint: right_ankle_pitch_joint (vs actuator_targets) |
| Non-foot contacts | recorded | 4 events | 2.14 s | Pairs: floor/right_shin (4 events across 4 ticks) |
| Sample coverage | recorded | 473 samples | — | Duration 9.44 s; max gap 20.0 ms; all observation signals present |
| Maximum sample gap | recorded | 0.02 s | 0.02 s | 20.0 ms largest step interval |
| End-of-trial base height | recorded | 0.73747 m | 9.44 s | Above fall_base_height threshold (0.5 m) at end of trial |
| End-of-trial body tilt | recorded | 2.64 deg | 9.44 s | Upright cosine 0.9989 |

### Not Recorded (`not_checked`)

- **Joint torque** (`torque`, robot): Not recorded in simulator or robot observation streams
- **Motor current** (`current`, robot): Not recorded in simulator or robot observation streams
- **Actuator temperature** (`temperature`, robot): Not recorded in simulator or robot observation streams
- **Battery state** (`battery`, robot): Not recorded in simulator or robot observation streams
