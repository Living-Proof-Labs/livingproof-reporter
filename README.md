# livingproof-reporter

## Scope

Display saved results and synchronized evidence in a browser. Read JSON at view time so older runs benefit from viewer updates. No trial execution or storage management.

## Technology

Static HTML, CSS and JavaScript. Ship a versioned bundle; no server runtime.

## Role in Living Proof

Reporter is the static viewer. It reads `index.json` and each run's JSON at view time, so a viewer update also improves the display of old runs. It ships as a release tarball that is copied into the Living Proof image, not as an npm package.

```mermaid
flowchart LR
    V["Verifier<br/>runs a trial"] -->|writes| J["Run JSON<br/>one file per run"]
    J -->|files| R["Results tool"]
    R -->|"runs/id.json"| F[("Results folder")]
    F <-->|"push and pull"| A["Store adapters<br/>such as GitHub artifacts"]
    F -->|copied by| S["Assemble<br/>one static directory"]
    W["Viewer and<br/>evaluator views"] -->|copied by| S
    S -->|"served locally or<br/>published to Pages"| B["Browser"]
    classDef here fill:#ffe08a,stroke:#b8860b,stroke-width:3px,color:#000
    class S,W,B here
```

*Highlighted: this repository's part.*

## Contracts

- **Index and folder layout** (consumed): defined by Results as versioned JSON Schemas. The viewer reads the index first, then fetches the runs it lists.
- **Run result and evaluator results** (consumed): evaluator runtime views ship with their evaluators and are assembled next to this viewer.
- **Viewer bundle** (produced): a versioned release tarball of static files.

## Connections

- [Results](https://github.com/Living-Proof-Labs/livingproof-results) provides the folder that the viewer reads.
- [Report Action](https://github.com/Living-Proof-Labs/report-action) publishes the assembled directory to Pages. It never reruns verification.
- [Living Proof](https://github.com/Living-Proof-Labs/livingproof) is the coordinator. It discovers this package's command through the `livingproof.capability.commands` Python entry point ([plugin docs](https://github.com/Living-Proof-Labs/livingproof/blob/main/docs/plugins.md)). It runs the steps in order, and it refuses contract versions that don't match. This package never imports the umbrella CLI. CI workflows call the same commands. It also serves the assembled directory locally over HTTP.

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
    C->>D: write index.json
    alt Local
        U->>C: serve
        B->>C: GET index.json over HTTP
        B->>C: GET runs/id.json
    else CI
        U->>D: publish to Pages
    end
```

## Design decisions

These were agreed in discussion on 2026-12-07. They are the intended design. Not all of it is built yet.

- **The results folder is the interface.** It is also the default store, and it uses only the filesystem: `runs/<id>.json`, plus an `index.json` derived from the runs. The index can be rebuilt at any time, so it is never the source of truth.
- **Each run has a UUIDv7 id.** UUIDv7 ids are ordered by time, so runs sort without a lookup. A run file says what ran and its provenance, but never where it is stored. The results tool turns the id into a location.
- **Adapters push and pull.** Every non-filesystem store is an adapter with two jobs: push a folder's new runs up, and pull runs back down into the same folder layout. Both are keyed by id, so repeating either is safe.
- **The viewer is static.** The viewer and the evaluator views are static files in the Living Proof image. An assembly step puts them and the results folder into one directory. The CLI serves that directory over HTTP for local viewing, because a browser can't fetch JSON over `file://`. The report Action publishes the same directory to Pages. There is no server-side code.
- **Verify and report are separate.** Verify is read-only, and report deploys Pages. Workflows never request `pull-requests: write`, and results never go into PR comments.
- **CI wrappers stay thin.** CI integrations only call tested package code, because they will be rewritten for GitLab, CircleCI and others. Contracts ship as versioned packages with JSON Schemas. The `livingproof` coordinator refuses mismatched contract versions. `>=` floors state true minimums, and only `uv.lock` moves.
