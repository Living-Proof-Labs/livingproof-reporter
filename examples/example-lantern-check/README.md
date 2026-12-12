# Example Lantern Check (example data, never published)

A made-up evaluator that exists only to show how an evaluator can ship its
own report view. It checks nothing. Nothing it shows was measured.

It is a tiny Python package with:

- `src/example_lantern_check/view/`: the built static view (`index.html`,
  `view.js`, `view.css`), shipped as package data.
- A registration in `pyproject.toml`: the entry point group
  `livingproof.evaluator_views` maps the evaluator id `example-lantern-check`
  to this package.

The reporter's development setup installs it in editable mode (see the
`dev` group and `[tool.uv.sources]` in the repository's `pyproject.toml`), so
`livingproof report assemble` finds the view through the installed
registration, the same way it would find a real evaluator's view.

The view follows the reporter's view contract,
[`docs/evaluator-views.md`](../../docs/evaluator-views.md).

## AI Agent

The same development-only distribution also registers `ai-agent`, with
its own HTML in `src/example_lantern_check/ai_agent/view/`. Open **AI Agent**
in the advisory run in the evaluator views gallery. The panel introduces
reviewing a run with ChatGPT. On the public gallery, **Evaluate with ChatGPT**
opens a new tab with a short prompt linking to the selected run. It does not
send the prompt or submit an evaluation. Local reports don’t show the link.
