# Agent instructions

<!-- renovate: guidelines -->
[collaboration-guidelines v10.0.46](https://github.com/Living-Proof-Labs/collaboration-guidelines/blob/v10.0.46/AGENTS.md)
applies, with its procedures, to every change in this repository.
Resolved adoption commit: `d8192d8af6d671de422b9ea2ae0105ab43bf877f`.

Local additions:
- This repository provides the `livingproof-reporter` distribution and its
  `report` entry point under `livingproof.commands`.
- Do not depend on the `livingproof` umbrella CLI.
- Keep the shipped viewer static HTML, CSS, and browser JavaScript reading
  `index.json` and run JSON at view time. No Python HTML renderer, and no
  Node runtime in that built output. Node is only for the Vite build under
  `viewer/`. No trial execution or storage management.
- Original repository content is Apache-2.0.
- Use `task setup` and `task verify`.
- Substantive changes stay in a draft pull request until independent review.
- Do not enable new registry/security permissions or alter organization settings.
