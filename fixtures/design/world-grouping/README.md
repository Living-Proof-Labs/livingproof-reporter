<!-- SPDX-License-Identifier: Apache-2.0 -->

# World-grouped history design fixture

Example data — fictional runs for design. Regenerate with:

```sh
uv run --locked python fixtures/design/world-grouping/generate.py
```

Contains 13 fictional runs across 7 scenarios in 3 groups so the viewer's
world-grouped Scenarios list (interactive and printable) is directly previewable
while `history-example/` stays intact as the flat-list (`<= 5` scenarios) state:

- **Corner hallway** (`hallway-corner`, 3 scenarios: 1 passed, 2 failed)
- **Open hallway** (`hallway-open`, 3 scenarios: 1 passed, 1 failed, 1 inconclusive)
- **No world recorded** (1 scenario: 1 passed, 0 failed — placed last)

Every run uses fictional evaluators only (`example-path-check`,
`example-timing-check`, `example-clearance-check`).
