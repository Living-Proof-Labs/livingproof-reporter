# livingproof-reporter

Status: the static viewer and `serve` under `livingproof report` are released in this package. Each GitHub release attaches `livingproof-reporter-viewer-<version>.tar.gz` beside the wheel and sdist. That tarball is not published to PyPI.

## Scope

Display saved results and synchronized evidence in a browser. Read JSON at view time so older runs benefit from viewer updates. No trial execution or storage management.

## Technology

Static HTML, CSS and JavaScript. The versioned bundle is the GitHub release tarball of those static files, with no server runtime inside it.

## Role in Living Proof

Reporter is the static viewer. It reads `index.json` and each run's `run.json` at view time, finding files by role, evaluator and trial from its `artifacts`, so a viewer update will also improve the display of old runs. It ships as a GitHub release tarball for copying into the Living Proof image, not as an npm package. Assembly will run through the `livingproof` CLI, Results code will write `index.json`, and `serve` is this package's plugin command (#1).

```mermaid
flowchart LR
    V["Verifier<br/>runs a trial"] -->|writes| J["Run JSON<br/>one file per run"]
    J -->|files| R["Results tool"]
    R -->|"runs/id/"| F[("Results folder")]
    F <-->|"push and pull"| A["Store adapters<br/>such as GitHub artifacts"]
    F -->|copied by| S["Assemble<br/>one static directory"]
    W["Viewer and<br/>evaluator views"] -->|copied by| S
    S -->|"served locally or<br/>published to Pages"| B["Browser"]
    classDef here fill:#ffe08a,stroke:#b8860b,stroke-width:3px,color:#000
    class W,B here
```

*Highlighted: this repository's part.*

## Contracts

- **Index and folder layout** (to consume): defined by Results as versioned JSON Schemas. Results code will write `index.json`, and the viewer will read it first, then fetch the runs it lists.
- **Run result and evaluator results** (to consume): evaluator runtime views will ship with their evaluators and will be assembled next to this viewer.
- **Viewer bundle** (produced): a versioned GitHub release tarball of the static viewer files. It is not published to PyPI.

## Relationships

Reads the [Results](https://github.com/Living-Proof-Labs/livingproof-results) format. [Report Action](https://github.com/Living-Proof-Labs/report-action) publishes the viewer and result index.

In the planned design:

- [Results](https://github.com/Living-Proof-Labs/livingproof-results) will provide the folder that the viewer reads, and the code that writes `index.json`.
- [Report Action](https://github.com/Living-Proof-Labs/report-action) will publish the assembled directory to Pages. It will never rerun verification.
- [Living Proof](https://github.com/Living-Proof-Labs/livingproof) will be the coordinator. It will discover this package's command through the `livingproof.commands` Python entry point ([plugin docs](https://github.com/Living-Proof-Labs/livingproof/blob/main/docs/plugins.md)), once this repo's #1 adds it. It will run the steps in order and refuse contract versions that don't match. This package will never import the umbrella CLI, and CI workflows will call the same commands. It will also serve the assembled directory locally over HTTP, through this package's `serve` command.

### Assemble and serve

```mermaid
sequenceDiagram
    participant U as User or Report Action
    participant C as livingproof CLI
    participant D as Static directory
    participant B as Browser
    U->>C: assemble
    C->>D: copy viewer and evaluator views
    C->>D: copy the results folder
    C->>D: call Results code to write index.json
    alt Local
        U->>C: serve
        B->>C: GET index.json over HTTP
        B->>C: GET runs/id/run.json, then the files it lists
    else CI
        U->>D: publish to Pages
    end
```

## Design decisions

These were agreed in discussion on 2026-12-07. The static viewer, `serve`, and the viewer release tarball are built. The remaining points are the intended design and are not all built yet.

- **The results folder is the interface.** It will also be the default store, using only the filesystem: `runs/<id>/run.json` with that run's files beside it, plus an `index.json` derived from the runs. Results code will build and rebuild `index.json` from `runs/`, and both pull and assemble will call it. Because the index can be rebuilt at any time, it will never be the source of truth.
- **Each run will have a UUIDv7 id.** UUIDv7 ids are ordered by time, so runs will sort without a lookup. A run file will say what ran and its provenance, but never where it is stored. The results tool will turn the id into a location.
- **Adapters will push and pull.** Every non-filesystem store will be an adapter with two jobs: push a folder's new runs up, and pull runs back down into the same folder layout. Both will be keyed by id, so repeating either will be safe.
- **The viewer will be static.** The viewer and the evaluator views will be static files in the Living Proof image, delivered as release tarballs rather than npm packages. An assemble step, run through the `livingproof` CLI, will copy them and the results folder into one directory, and will call Results code to write `index.json`. The CLI will serve that directory over HTTP for local viewing, because a browser can't fetch JSON over `file://`. The report Action will publish the same directory to Pages. There will be no server-side code.
- **Verify and report will be separate.** Verify will be read-only, and report will deploy Pages. Workflows will never request `pull-requests: write`, and results will never go into PR comments.
- **CI wrappers will stay thin.** CI integrations will only call tested package code, because they will be rewritten for GitLab, CircleCI and others. Contracts will ship as versioned packages with JSON Schemas. The `livingproof` coordinator will refuse mismatched contract versions. (It has no version check today.)

The viewer reads runs through the `livingproof-results` contract: `serve` also serves `/run.schema.json`, the schema file shipped in the installed `livingproof-results` package, and the viewer refuses a run in a format that schema does not declare.

Older runs are no longer read. Flat run files (`runs/<id>.json`, listed in `index.json` by `path`) and runs in the 1.0.0 format are dropped: the viewer still lists them, but opening one shows that it is not supported. Re-run the trial with a current `livingproof-verifier` to get a `runs/<id>/run.json` run folder.

The standing org rule also applies: `>=` floors state true minimums, and only `uv.lock` moves.

## Commands

`livingproof report assemble --results-dir DIR --output OUT` copies the static viewer and a local results folder into one directory and writes an empty `.nojekyll` file at its root, so GitHub Pages serves the directory as static files. stdout is the resolved `OUT` path, one line. `livingproof report serve --results-dir DIR` serves a results folder on loopback HTTP.

Exit codes for `assemble`:

- `0` — the directory was written.
- `1` — refused. The results folder does not conform, a path is a symlink, the output path climbs through a missing directory, the output path ends in `..`, `DIR` and `OUT` overlap, `OUT` is not empty and not a conforming previous assemble, or a filesystem error stopped the write. stderr's first line names the reason, then one problem per line. `OUT` is left unchanged.
- `2` — usage error, reported by Click.

An existing directory is replaced only when it is empty, when it holds only a regular `.nojekyll` file, or when it is a previous assemble: every viewer file, `run.schema.json`, `index.json` and `runs/` are present, a regular `.nojekyll` file may also be present, and the directory conforms. A previous assemble that has no `.nojekyll` file, such as one written by an older release, is still replaced. A `.nojekyll` directory or symlink is refused. A directory that holds only other dotfiles, such as `.git/` or `.env`, is left unchanged. A results folder passed as `--output` is left unchanged.

If assemble is killed while it swaps the new directory into place, `OUT` can be absent for a moment. A hidden directory whose name is `.` plus the output name plus `.assemble-` or `.replaced-` may remain beside it. Those directories are safe to delete.

## Development container

GitHub Codespaces opens this repository from `.devcontainer/devcontainer.json`. That file uses the published Living Proof development image, pinned by its multi-arch index digest. Creating the container runs `task setup`. Inside the container, run the repository commands directly:

```sh
task setup
task verify
```

