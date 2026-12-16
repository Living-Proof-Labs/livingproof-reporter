# Scenario description design fixture

Example data — fictional runs for design. Regenerate with:

```sh
uv run --locked python fixtures/design/scenario-description/generate.py
```

These three fictional runs exercise the `"What this run does"` card:

- `01a27b00-0000-7000-8000-000000000001` (`example-hallway-described`): stores both `x-scenario-description` and `x-world`, plus `scenario` and `world` metadata in `run.json`.
- `01a27b00-0000-7000-8000-000000000002` (`example-hallway-world-only`): stores only `x-world` alongside `scenario` and `world` metadata in `run.json`, without `x-scenario-description`.
- `01a27b00-0000-7000-8000-000000000003` (`example-hallway-undescribed`): stores neither description file nor `scenario` metadata, so no empty card renders.
