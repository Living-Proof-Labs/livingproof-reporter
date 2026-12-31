# livingproof-reporter

Status: the static viewer and `serve` under `livingproof report` are released in this package. Each GitHub release attaches `livingproof-reporter-viewer-<version>.tar.gz` beside the wheel and sdist. That tarball is not published to PyPI.

## Scope

Display saved results and synchronized evidence in a browser. Read JSON at view time so older runs benefit from viewer updates. Historic results stay JSON, and a newer viewer renders the runs it can read in the updated style. No trial execution or storage management.

## Technology

The shipped viewer is static HTML, CSS, and browser JavaScript. The versioned GitHub release tarball is those static files and has no server runtime inside it. At view time the page reads `index.json` and each run's JSON in the browser. There is no Node runtime and no Python HTML renderer on that path. Dynamic means the page renders in the browser from the saved JSON.

The viewer sources are in `viewer/`. `task viewer:build` writes the flat files under `src/livingproof_reporter/static/`. The candidate and release packaging jobs run that build, then pack the wheel and the release tarball from those files.

## Role in Living Proof

Reporter is the viewer for saved results. It reads `index.json` and each run's `run.json` at view time, finding files by role and producer (`verifier` or an evaluator id) from its `artifacts`, as `livingproof-results` 4.0.0 or later writes them, so a viewer update also improves the display of runs it can read.

When `index.json` lists more than one run, the page opens on a run history page: the trial names, then every run newest first by run id, grouped by the reader's day, each with its stored evaluator marks and verdict and a link to its report. Each trial name links to a Compare runs view for that name: a summary of its runs (pass rate from the stored verdicts, median trial time from the stored start and completion times, the latest run, findings from the stored evaluator results, a trend, and its repeat variants) and a sortable table with one row per run. The page fragment names the view (`#run=<id>` opens one run's report, `#run=<id>&evaluator=<evaluator id>` opens and focuses that evaluator's panel, and `#compare=<trial name>` opens Compare runs). An index with one run opens that run's report.

The Python wheel is how the Living Proof CLI, Report Action, and the candidate system test install Reporter. The viewer files are bundled in that wheel with the Python CLI plugin. The GitHub release tarball remains the built static files. Reporter is not an npm package.

**Superseded on 2026-12-10.** An earlier note said Reporter ships as a GitHub release tarball for copying into the Living Proof image. The tarball is still attached to the release. The install path for the CLI, Report Action, and the candidate system test is the wheel. The full delivery note is under Proposed direction.

`livingproof report assemble` and `livingproof report serve` are this package's plugin commands. Assemble copies the viewer, any installed evaluator report views discovered through the `livingproof.evaluator_views` entry point, and the runs listed in the incoming `index.json` into one directory and calls Results code to rebuild `index.json`. Unlisted older runs kept beyond `limit` are not copied into the assembled output, and evaluator views are collected only from the copied runs. The rebuild keeps the incoming index's `limit`, `source`, and `more_available` (introduced in livingproof-results 4.4.0; supported without an extra stored run in livingproof-results 4.11.0 or later, which this package requires), so a capped history such as "latest 20 runs" stays capped without publishing an unlisted run. An index without those keys assembles with `limit: null`, `source: null`, and `more_available: false`. See Contracts.

```mermaid
flowchart LR
    V["Verifier<br/>runs a trial"] -->|writes| J["Run JSON<br/>one file per run"]
    J -->|files| R["Results tool"]
    R -->|"runs/id/"| F[("Results folder")]
    F <-->|"push and pull"| A["Store adapters<br/>such as GitHub artifacts"]
    F -->|copied by| S["Assemble<br/>one static directory"]
    W["Viewer"] -->|copied by| S
    S -->|"served locally, or deployed<br/>by the caller's workflow"| B["Browser"]
    classDef here fill:#ffe08a,stroke:#b8860b,stroke-width:3px,color:#000
    class W,B here
```

*Highlighted: this repository's part. Evaluators may also ship their own sandboxed HTML views rendered alongside the generic card.*

## Proposed direction (2026-12-10)

This is the proposed direction from the 2026-12-10 discussion, under review in this pull request. A sentence below says when the repository already does the thing. Everything else in this section is proposed, not a claim that it is built.

### Build

The viewer will be built with Vite, plain HTML and CSS, and a little TypeScript. React and other heavy frameworks are outside this design. Node is used for development and builds only. The shipped viewer stays static HTML, CSS, and browser JavaScript that reads `index.json` and each run's JSON at view time. There is no Node runtime and no Python HTML renderer at view time. Dynamic means the page renders in the browser from the saved JSON.

The Vite project is already in `viewer/`. It builds this page from plain HTML, CSS, and a little TypeScript, and writes `src/livingproof_reporter/static/`. The packaging jobs run that build before they pack the wheel and the release tarball.

### Delivery

The Python wheel stays the delivery format. The built viewer files are bundled in the wheel alongside the Python CLI plugin, so the Living Proof CLI, Report Action, and the candidate system test keep installing Reporter the same way. The Node build runs before packaging, and the packaged files are the built output. The GitHub release viewer tarball remains the built static files.

The wheel, the plugin entry point, and the release tarball are already how this package is published. The Node build is in `viewer/`. The packaging jobs run `task viewer:build` before they pack, so the wheel and the release tarball ship that fresh build.

### Serve

Python is the runtime for the CLI. `livingproof report serve --results-dir DIR` starts a local HTTP server and serves the bundled viewer and the saved results. The browser reads `index.json` and the run files and renders the report. Nothing reruns or rewrites results. The flag name stays `--results-dir`. A suggestion to call it `--path` was not agreed. This command is already released. Commands records the flag.

### Publish

`assemble` exports the viewer and a copy of the selected results as a directory. That directory can be served from GitHub Pages or any static web server. People opening a published report need only a browser. They do not need Python or Node. Static hosting is not a hard requirement on the page design. The assembled output must still be servable from GitHub Pages or locally. A tarball of that assembled directory is left unspecified until someone needs to share one. This contract names no command, filename, or release asset for it. The GitHub release viewer tarball is a different file: the built viewer files only.

Report Action calls `assemble` and uploads that directory as a workflow artifact. It does not deploy GitHub Pages. The caller's workflow deploys the artifact to Pages when a site is wanted.

`assemble` already writes that directory, including an empty `.nojekyll` file, as Commands describes.

### Print

Reports get a print layout through a CSS print stylesheet, on the same pattern as the mobile layout. The browser's Print and Save as PDF use that stylesheet. The print stylesheet is not in the repository yet. The report is a single column of cards on a desktop width and on a narrow window, with the run list above the verdict and the stored sections. Building PDFs in continuous integration with a headless browser is a possible later option. It is not part of this agreement.

### First milestone

Use the saved system-test runs under `fixtures/system-test` unchanged. They, `fixtures/local` and `fixtures/design/g1-hallway/` were moved once to the `livingproof-results` 4.0.0 layout (files out of `trials/<trial>/`, evaluator results at `evaluators/<id>/result.json`, and `run.json` titles, descriptions, sizes and producers added); every other saved byte is unchanged. Start with `fail`, then check `pass` and `advisory`. A failing report is where the verdict and the evaluator cards have the most to explain, and the saved files stay unchanged. Get those cards working on desktop and mobile. Then verify that Reporter continuous integration can preview the candidate wheel.

Design fixtures live in this repository under `fixtures/design/`, kept apart from `fixtures/system-test` and `fixtures/local`. `fixtures/design/g1-hallway/` is one saved results folder, copied unchanged. `fixtures/design/history-example/` is fictional example data for history design, labelled as such. `fixtures/design/README.md` records where the saved files came from and what the example data is. Changes to the Results contract wait until a real case needs them.

The shipped page shows the run verdict and the stored provenance as a single column of cards on a desktop width and on a narrow screen. Each stored evaluator is a circular mark with the evaluator name and a verdict pip, above that evaluator's details. Reporter continuous integration builds a candidate wheel, installs it, and attaches a preview artifact for the pass, fail, and advisory cases. Those uploaded reports, and `serve` and `assemble` of the unchanged saved runs from that installed wheel, load the page, its scripts, styles, JSON, and artifact links under a repository URL prefix such as `/livingproof-reporter/`. The verdict and evaluator cards still show.

### Data and the page

Historic results are JSON. A newer viewer renders a run in a supported format in the updated style, without rewriting the saved files and without rerunning the trial. Flat run files and the 1.0.0 format stay unsupported, as Design decisions describes. This agreement does not promise to render a dropped format. A Results contract change waits until a real case needs it.

## Contracts

- **Index and folder layout** (to consume): defined by Results as versioned JSON Schemas. Results code writes and rebuilds `index.json`. The viewer reads it first, then fetches the runs it lists.
- **Evaluator cards** (to consume): drawn from display fields already stored in the Results JSON. On the run, each evaluator's `id`, `version`, and `verdict`. On the evaluator result, the `descriptor` (title, short title, purpose, version, tier, findings, and icon) and any `evaluator-output` artifacts. When `descriptor.facts` stores rows, the card also shows those rows, grouped as checks (failed, then passed), not checked, and settings. A result with no facts does not gain those groups. The run detail shows stored provenance under Provenance. Verifier version, commit, and completed time stay listed. Config ref, config digest, and CI run are listed when the run stores that field. A stored null stays visible and empty, and a field the run does not store is omitted. A simulator object adds each stored name, distribution, version, and entry point the same way. An `installed_packages` array adds each stored package name and version, wheel filename, and wheel SHA-256 digest (shown shortened with tooltip and copy button, and in full on printable pages). When an evidence manifest stores a trial plan or a trial results list, the page shows a Trials section. That section shows each stored result row, exactly as stored. The run's trial name appears once, in Run details. It does not show the plan's trial count or the manifest's trial count. A manifest that stores neither, including an empty object, does not add that section. When the open run stores an artifact with role `observation`, the page shows an Evidence section after Trials and before Files. Each stored observation is a link to that file, plus the media type and sha256 when the artifact stores them. A run with no observation artifact does not add that section. After the other sections, the page shows the saved text of the open run's `run.json` under Full lossless report. That text is the file the page fetched. The page does not reformat it or add fields. The shipped page shows the run verdict, the stored provenance, and those display fields. Each stored evaluator is a circular mark above the selected evaluator's details. When an evaluator registers a static view through the `livingproof.evaluator_views` entry point, `assemble` and `serve` expose its view files under `evaluators/<id>/view/` (`evaluators/views.json`), and the viewer renders it inside a sandboxed `iframe` (`livingproof-view/1` protocol) alongside an All stored fields disclosure and `evaluator-output` images. Per-test evaluator internals and health bookmarks remain outside this contract.
- **Viewer bundle** (produced): the Python wheel, which bundles the CLI plugin and the viewer files, and a versioned GitHub release tarball of the built static viewer files. The tarball is not published to PyPI. The Node build lives in `viewer/` and writes `src/livingproof_reporter/static/`. The packaging jobs run that build, and the wheel and the release tarball pack that directory.

## Relationships

Reads the [Results](https://github.com/Living-Proof-Labs/livingproof-results) format. [Report Action](https://github.com/Living-Proof-Labs/report-action) calls `assemble` and uploads the directory as a workflow artifact. It does not rerun verification, and it does not deploy GitHub Pages.

- [Results](https://github.com/Living-Proof-Labs/livingproof-results) provides the folder that the viewer reads, and the code that writes `index.json`.
- [Report Action](https://github.com/Living-Proof-Labs/report-action) assembles the directory and uploads it as a workflow artifact. The caller's workflow deploys that artifact to Pages when a site is wanted. Report Action does not rerun verification.
- [Living Proof](https://github.com/Living-Proof-Labs/livingproof) is the coordinator. It discovers this package's command through the `livingproof.commands` Python entry point ([plugin docs](https://github.com/Living-Proof-Labs/livingproof/blob/main/docs/plugins.md)). This package does not import the umbrella CLI. Continuous integration workflows call the same commands. The coordinator is intended to run the steps in order and to refuse contract versions that do not match. It has no version check today. Local viewing is this package's `serve` command, which serves the bundled viewer and the saved results. It does not have to be pointed at an assembled directory.

### Assemble and serve

```mermaid
sequenceDiagram
    participant U as User or Report Action
    participant C as livingproof CLI
    participant D as Static directory
    participant B as Browser
    alt Local
        U->>C: serve --results-dir DIR
        C->>B: bundled viewer over HTTP
        B->>C: GET index.json, then the run files
        Note over B: The browser renders the report. Nothing is rerun or rewritten.
    else Assemble
        U->>C: assemble
        C->>D: copy the viewer and a copy of the results
        C->>D: Results code rebuilds index.json
        U->>D: upload the directory as an artifact
        Note over U,D: The caller's workflow deploys that artifact to Pages when it wants a site. Assemble does not deploy.
        B->>D: GET index.json, then the run files
    end
```

## Design decisions

These were agreed in discussion on 2026-12-07. The static viewer, `serve`, and the viewer release tarball are built. The remaining points are the intended design and are not all built yet. Where this section disagrees with [Proposed direction (2026-12-10)](#proposed-direction-2026-12-10), the later proposal supersedes it.

- **The results folder is the interface.** It will also be the default store, using only the filesystem: `runs/<id>/run.json` with that run's files beside it, plus an `index.json` derived from the runs. Results code will build and rebuild `index.json` from `runs/`, and both pull and assemble will call it. Assemble already calls that rebuild, copying only the runs listed in `index.json` and collecting evaluator views only from those runs. The run list is derived from `runs/` and can be rebuilt from the stored runs, while `index.json` also carries `limit`, `source`, and `more_available` (capped indexes with an integer `limit` and `more_available: true` are supported without an extra stored run in `livingproof-results` 4.11.0 or later); callers such as `assemble` pass those descriptor fields explicitly to `rebuild_index` to preserve them across rebuilds.
- **Each run will have a UUIDv7 id.** UUIDv7 ids are ordered by time, so runs will sort without a lookup. A run file will say what ran and its provenance, but never where it is stored. The results tool will turn the id into a location.
- **Adapters will push and pull.** Every non-filesystem store will be an adapter with two jobs: push a folder's new runs up, and pull runs back down into the same folder layout. Both will be keyed by id, so repeating either will be safe.
- **The viewer is static files, read in the browser.** Assemble copies the viewer, any registered evaluator views, and the results folder into one directory and calls Results code to write `index.json`. Report Action uploads that directory as a workflow artifact. The caller's workflow deploys it to Pages when a site is wanted. Local viewing uses `serve`, because a browser cannot fetch JSON over `file://`. **Superseded on 2026-12-10:** delivery as release tarballs copied into the Living Proof image, the line that there will be no server-side code, and the line that report itself deploys Pages. Delivery is the Python wheel, the release tarball remains the built static files, and `serve` is a local file server. The page still has no rendering runtime. See Proposed direction.
- **Verify and report stay separate.** Verify is read-only. Report assembles a directory and uploads it as an artifact. The caller's workflow deploys that artifact to Pages when a site is wanted. Workflows will never request `pull-requests: write`, and results will never go into PR comments.
- **CI wrappers will stay thin.** CI integrations will only call tested package code, because they will be rewritten for GitLab, CircleCI and others. Contracts will ship as versioned packages with JSON Schemas. The `livingproof` coordinator will refuse mismatched contract versions. (It has no version check today.)

The viewer reads runs through the `livingproof-results` contract: `serve` also serves `/run.schema.json`, the schema file shipped in the installed `livingproof-results` package, and the viewer refuses a run in a format that schema does not declare.

Older runs in a dropped format are not rendered. Flat run files (`runs/<id>.json`, listed in `index.json` by `path`) and runs in the 1.0.0 format are dropped: the viewer still lists them, but opening one shows that it is not supported. Re-run the trial with a current `livingproof-verifier` to get a `runs/<id>/run.json` run folder. A newer viewer's updated style applies to runs the current contract can express. Restoring a dropped format would be a Results contract change, and that change is deferred until a real case needs it.

The standing org rule also applies: `>=` floors state true minimums, and only `uv.lock` moves.

## Commands

`livingproof report assemble --results-dir DIR --output OUT` copies the static viewer and a local results folder into one directory and writes an empty `.nojekyll` file at its root, so GitHub Pages serves the directory as static files. stdout is the resolved `OUT` path, one line. `livingproof report serve --results-dir DIR` starts a local HTTP server on loopback and serves the bundled viewer together with the saved results in `DIR`. The browser reads `index.json` and the run files and renders the report. The command does not rerun or rewrite results. The results flag on both commands is `--results-dir`.

**Printable pages (CI step).** `tools/printable/prerender.sh OUT` runs after `assemble` in CI and writes `OUT/print/<run-id>/index.html` for each run, plus `OUT/print/index.json` and `OUT/print/index.html`, a script-free list of every run's page. It then adds a plain "Printable version for reading without JavaScript" link and a `rel="alternate"` link to `OUT/index.html`, so a fetch without JavaScript finds them. Binary files on the pages get a short plain-text hint, such as how to read an MCAP recording. Each page is the viewer's run page prerendered in headless Chrome with print media, saved without scripts, so it renders without JavaScript and chat bots can read it. The step needs Node and Chrome or Chromium and is not part of the package. The viewer shows its Printable links only for runs listed in `print/index.json` and requests that list only when `index.html` carries the `rel="alternate"` printable link. See [Printable run pages](docs/printable-pages.md).

Exit codes for `assemble`:

- `0` — the directory was written.
- `1` — refused. The results folder does not conform, a path is a symlink, the output path climbs through a missing directory, the output path ends in `..` or has `..` after a folder name (a leading `..`, as in `../site`, is fine), `OUT` is the current directory or holds it, `DIR` and `OUT` overlap, `OUT` is not empty and not a conforming previous assemble, or a filesystem error stopped the write. stderr's first line names the reason, then one problem per line. `OUT` is left unchanged.
- `2` — usage error, reported by Click.

An existing directory is replaced only when it is empty, when it holds only a regular `.nojekyll` file, or when it is a previous assemble: every viewer file, `run.schema.json`, `index.json` and `runs/` are present, a regular `.nojekyll` file may also be present, as may the `evaluators/` folder of views and the `print/` folder of printable pages that the CI step in `tools/printable/` adds, and the directory conforms. A previous assemble that has no `.nojekyll` file, such as one written by an older release, is still replaced. A `.nojekyll` directory or symlink is refused. A directory that holds only other dotfiles, such as `.git/` or `.env`, is left unchanged. A results folder passed as `--output` is left unchanged.

If assemble is killed while it swaps the new directory into place, `OUT` can be absent for a moment. A hidden directory whose name is `.` plus the output name plus `.assemble-` or `.replaced-` may remain beside it. Those directories are safe to delete.

## Development container

GitHub Codespaces opens this repository from `.devcontainer/devcontainer.json`. That file uses the published Living Proof development image, pinned by its multi-arch index digest. Creating the container runs `task setup`. Inside the container, run the repository commands directly:

```sh
task setup
task verify
task viewer:build
```

The published development image already provides Node 24 and npm, which `task setup` and `task viewer:build` use. This repository does not change that image.

