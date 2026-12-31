# Living Proof Reporter

Displays stored results in a browser.

## System-test reports

Open a saved mock run to inspect its verdict, evaluator cards, and observations.
Each Reporter release renders the same three results from
[system-test run 48432734074](https://github.com/Living-Proof-Labs/livingproof-reporter/actions/runs/48432734074),
moved to the `livingproof-results` 4.0.0 layout.

- <a href="examples/pass/">Passing report</a>
- <a href="examples/fail/">Failing report</a>
- <a href="examples/advisory/">Advisory report</a>

To try a pull request, open its verification run and download the
`reporter-candidate-report-<case>-<run_id>-<attempt>` artifact. Extract it,
run `python3 -m http.server --bind 127.0.0.1` inside the extracted folder,
and open <http://127.0.0.1:8000/>. The same files also load when that folder
is hosted under a repository prefix such as `/livingproof-reporter/`, which
is how a GitHub Pages project site is served. The page, its scripts, and its
styles use relative links.

## Gallery

Open a saved run rendered by the current viewer. Design examples hold made-up
evaluators only, while the Run Integrity and Scenario entries hold real
evaluations of saved simulations; every folder stays separate from the
system-test reports above.

- <a href="gallery/g1-hallway/">G1 hallway report</a>. Example data — fictional evaluator on a saved run.
- <a href="gallery/history-example/">History example report</a>. Example data — fictional runs for design (3 scenarios, flat list).
- <a href="gallery/world-grouping/">World-grouped history example report</a>. Example data — fictional runs across multiple worlds, showing expandable world groups, verdict roll-ups (including inconclusive), and the grouped printable index.
- <a href="gallery/evaluator-views/">Evaluator views example report</a>. Example data — a made-up evaluator that ships its own report view.
- <a href="gallery/run-integrity/">Run Integrity report</a>. Real saved Unitree G1 hallway simulation run evaluated by Run Integrity — shows Run Integrity's own report view and its recording timeline on the printable page.
- <a href="gallery/scenario/">Scenario report</a>. Real saved Unitree G1 hallway simulation runs (passing and failing) evaluated by Scenario — shows Scenario's own report view and path map on the printable page.
- <a href="gallery/g1-hallway-baseline/">G1 hallway baseline report</a>. A real current-format Unitree G1 hallway simulation run with both Scenario and Run Integrity, its trial video, robot, scenario, world and CI run. It is the fixture for matching the legacy G1 hallway report.
- <a href="gallery/g1-hallway-deliberate-failure/">G1 hallway, deliberate failure (tightened exit-crossing limit) report</a>. The same G1 hallway run in CI, failing on purpose: the Scenario evaluator was given an 8 s exit-crossing limit instead of the scenario's 27 s. Opening Scenario's mark shows its own stored reason, and the printable page shows it without a click. `fixtures/g1-hallway-deliberate-failure/README.md` records the change and the source run.
- <a href="gallery/go1-hallway/">Go1 hallway report</a>. A real current-format Unitree Go1 hallway simulation run in MuJoCo, from the Go1's own CI, with both Scenario and Run Integrity and its trial video. It shows the Go1's report renders the way the G1's does.
- <a href="gallery/t1-hallway/">Booster T1 hallway report</a>. A real current-format Booster T1 hallway simulation run in MuJoCo, from the T1's own CI, with both Scenario and Run Integrity and its trial video. It shows the T1's report renders the way the G1's does.
- <a href="gallery/health/">Health report</a>. Two real saved qualification runs from the <code>livingproof:17.9.23</code> stack with the advisory Health evaluator: a failing Booster T1 doorway run (fell, peak tilt 100.9°) and a passing Unitree G1 hallway run (peak tilt 6.157° across the trial, 2.639° at the end). It shows the Health panel's Robot health trial summary, with peak and final tilt and base height for the structured <code>upright</code> item, plus contacts and host vitals.

The G1 hallway page is the saved results folder from
[livingproof-unitree-g1 run 48509567216](https://github.com/Living-Proof-Labs/livingproof-unitree-g1/actions/runs/48509567216),
with its one evaluator result replaced by a fictional one. The design
examples use made-up evaluators only (Example Path Check, Example Timing Check
and Example Clearance Check), so they never read as output from a real
evaluator. `fixtures/design/README.md` records that artifact and its checksums.
The Run Integrity entry pairs a saved simulation run (`fixtures/run-integrity/`)
with the real Run Integrity evaluator and its recording timeline view. The
Scenario entry pairs two real saved simulation runs (`fixtures/scenario/`,
one failing and one passing) with the real Scenario evaluator, its view, and
its path maps.

The evaluator views example shows five runs of Example Lantern Check, a
made-up evaluator that ships its own view: pass, fail and advisory variants, a
timeline replayed with a slider, and a result told through images and a short
clip. See [Evaluator views](evaluator-views.md) for how a view is shipped and
loaded.

Every published report also has printable pages, one per run at
`print/<run-id>/`, written by a CI step after assembly. They render without
JavaScript, so chat bots and `curl` can read every verdict, finding and file.
See [Printable run pages](printable-pages.md).

The history example report opens on its run history page with 3 scenarios in a
flat list (the `<= 5` scenario fallback), then every fictional run newest first,
grouped by day. The world-grouped history example report adds 7 scenarios across
two named worlds plus a "No world recorded" bucket so you can preview expandable
world groups, latest-run verdict roll-ups (including inconclusive), and the
grouped printable index. Each run's View report link opens that run's report.

## Scope

Display saved results and synchronized evidence in a browser. The viewer reads JSON
at view time, so older runs benefit from viewer updates. No trial execution or
storage management.

## Current limits

- The static viewer and `serve` are released. Each GitHub release attaches the viewer
  tarball beside the wheel and sdist; the tarball is not published to PyPI.
- Parts of the [repository overview](../README.md) record agreed design that other
  repositories own and track.

## First useful action

Assemble a results folder and the viewer into one static directory, then serve a
results folder locally:

```sh
livingproof report assemble --results-dir DIR --output OUT
livingproof report serve --results-dir DIR
```

Every command and option is on the [Commands](../commands.md) page. What the
reporter reads and writes is on [Contracts](../contracts.md).

- [Documentation home](https://docs.livingprooflabs.com/)
- [Repository overview](../README.md)
- [Contribute](contribute.md)
- [Help](../help.md)

## Versioned reports

Publish a version with its own viewer and index at `reports/<version>/`:

```sh
livingproof report versioned --version 1.2.3 --results-dir results --output site/reports --previous-site https://example.com/project/ --keep 10
```

Use `--viewer-dir` instead of `--results-dir` to copy an already assembled
viewer. `--previous-site` is the root URL of the previously published site;
its earlier versions are copied without rerunning verification. Alternatively,
`--previous-dir` reads a local directory of previously published versioned
reports. Publishing the same version again replaces that version.

The single retention setting is `--keep`, which defaults to **10**. It is the
maximum number of unprotected versions to retain. Each publication starts with
the newest versions in version order and prunes older ones; the site size limit
can prune additional older versions.
The command writes a separate reports directory and does not change the rolling
viewer. If a retained earlier file cannot be restored, the command fails.
When the previous site returns a transient HTTP 5xx or 429 response, or the
connection fails, the reporter tries each request up to five times with
exponential backoff. It stops if all attempts fail, without publishing partial
output. A 404 is not retried: it means the file is absent, and a missing retained
file still fails the publication.
HTTP 429 rate limiting allows up to six attempts. The reporter waits for
Retry-After when the server provides it, capped at 60 seconds; otherwise it uses
exponential backoff with jitter. Downloads start with up to eight concurrent
requests, reduced from the previous sixteen. A 429 pauses all downloads from that
site for the same cooldown and reduces their concurrency to two.
Each retry attempt and final retry exhaustion is logged to standard error with
the request method, report path, attempt count, HTTP status or connection error,
any `Retry-After` header (noting values capped at 60 seconds or unrecognized),
wait duration, and (for HTTP 429) shared concurrency reduction. Requests that
succeed after retrying log the method, report path, and attempt count.

Repeat `--protect <version>` for each version that must never be pruned, for
example `--protect 1.0.0 --protect 1.1.0`. Protected versions are carried forward
and do not count toward `--keep`. Pass the complete list on every publication;
a version that is no longer protected is subject to normal pruning on the next
publication. Protection preserves an existing report; it cannot recreate a
version that was never published or was already pruned. If a protected version
is unavailable, the command prints a warning. GitHub workflow artifacts expire,
so do not rely on them to recover earlier published versions.

`--max-site-size-mb` limits the assembled site and defaults to **950** MB
(1 MB = 1,000,000 bytes). When the output is a directory named `reports`, the
check counts its parent directory, including the rolling viewer and other site
files. Use `--site-dir` to name the site root explicitly. With another output
name and no `--site-dir`, it checks the versioned reports directory. The check
runs after compression. If the site exceeds the limit, the command always
keeps every protected version and the newest version. It then adds the remaining
unprotected versions from newest to oldest while the whole site fits, and prunes
the older versions that do not fit. Each version pruned this way is written to
the log, listed in the command summary and in the GitHub Actions job summary,
and recorded in `reports/index.json` under `pruned_for_size`. A pruned version
is not carried into later publications.

Every pruned version is named in the log with its reason, its size, the site
sizes and the applicable limit. This includes pruning by `--keep`, pruning by
`--max-site-size-mb`, workflow versions excluded by retention, and the overlay
size guard. The catalog records each version's `size_bytes`; for older catalogs
without that field, the reporter measures the previous files. If those excluded
files cannot be measured, publication continues and the log says that the size
is unknown and why. Excluded workflow versions use the compressed archive sizes
from the GitHub API metadata, without downloading those archives; if the
metadata has no size, the log says the size is unknown.

The initial size check cannot count overlays that are added afterwards. After
adding overlays and pull request previews, check the combined site:

```sh
livingproof report enforce-site-size --site-dir combined-site --overlay scenarios
```

This command keeps the newest and protected versions and prunes older versions
when the combined site exceeds 950 MB. Change the limit with
`--max-site-size-mb`. With `--compress-trial-data`, an oversized site is first
compressed without changing the decoded report content: overlays are compressed
before any version is pruned. Retained versioned reports remain byte-for-byte
unchanged. If the required content still does not fit, the command fails and
restores the site.

If the protected versions and the newest version alone exceed the limit, the
command fails with an error stating the actual size and the limit, does not
write the versioned output, and leaves the rolling viewer unchanged. The command
never drops a protected version or raises the limit. The calling deployment must
stop when this command fails.

The page `reports/index.html` lists the retained versions, newest first, using
the same stylesheet as the report viewer.

The command also writes `404.html` at the site directory (`--site-dir`, or the
parent of an output directory named `reports`). GitHub Pages and GitLab Pages
serve this file with HTTP 404 for missing paths. A link to a pruned version
therefore shows that this versioned report is no longer published and links to
the `reports/` version list. If the site already has a `404.html` page, that
page's content is preserved for other missing paths and hidden for pruned report
links when JavaScript is enabled. When a missing path is outside `reports/` and
not under a pull request preview path, the recovery link uses the path prefix
from the page's canonical link or `--previous-site` rather than guessing from
the missing URL; otherwise it links to `/reports/`. The generated page counts
toward the site size limit and is not written if publication fails.

Use a viewer's own subfolder as the output to place versioned reports beside a
rolling viewer published at the site root: if the rolling viewer is `site/`,
`--viewer-dir site --output site/reports` writes `site/reports/<version>/`.

To publish complete saved results from completed default-branch workflow runs,
omit `--version` and the local input:

```sh
livingproof report versioned --github-repository owner/repo --github-workflow qualify.yml --output site/reports --previous-site https://example.com/project/ --rolling-viewer site/docs/reports --compress
```

The version comes from each run's recorded livingproof results. The first
publication includes the two most recent versions; later publications load only
newer workflow runs. Pull request runs are excluded.

To republish a site (for example, a pull request manual preview) without adding
a new version, pass **`--preserve-previous`** with `--previous-site` or
`--previous-dir` and omit `--version`, `--results-dir`, `--viewer-dir`, workflow
options, and compression options (`--compress`, `--compress-trial-data`,
`--compress-rolling`, and `--compress-above-bytes`). Pass the site's `--keep`,
`--protect`, and `--max-site-size-mb` values so retention and protection metadata
stay consistent:

```sh
livingproof report versioned --preserve-previous --output site/reports --previous-site https://example.com/project/
```

The command restores every retained version from the previous site (failing on
missing files, digest mismatches, or an unversioned `reports/index.json`), writes
an empty catalog when `reports/index.json` is absent (HTTP 404 for
`--previous-site`, or an existing `--previous-dir` without `index.json`), and
updates `404.html` when `--site-dir` is given or the output directory is named
`reports`.

`--compress` stores large JSON evidence with gzip compression, which the viewer
decompresses in the browser. In workflow mode, combining it with
`--rolling-viewer` also compresses that rolling viewer's large JSON evidence.
With a local input, `--compress-rolling DIRECTORY` does the same for another
rolling viewer. The rolling viewer's `index.json`, links, and run list stay
unchanged.

The compression threshold is `--compress-above-bytes`, default **1,000,000**
bytes (1 MB). Only JSON files larger than this threshold are compressed, and only
when compression reduces their size. `run.json`, result files, trial and trial
summary files, and files directly linked by the index or static HTML pages,
including review pages, keep their original names and remain uncompressed. This
lets a plain HTTP client request files such as `trial.json` directly.

### Compressing trial data

By default, trial data remains uncompressed. Add **`--compress-trial-data`** to
enable compression and also store trial-data JSON as gzip. This applies to files
named `trial.json`, JSON files under `runs/<run>/evidence-manifest/trials/`, and
artifacts whose role is `trial`, when they are larger than
`--compress-above-bytes` and compression reduces their size. It applies to newly
published versions and to a rolling viewer being compressed by the same command.
Earlier versions carried forward keep their existing storage.

```sh
livingproof report versioned --version 1.2.3 --viewer-dir site/docs/reports --output site/reports --compress-trial-data --compress-rolling site/docs/reports
```

Even with this option, `run.json`, result files, summary files, and files directly
linked by the index or static HTML pages remain uncompressed. The viewer can
still open compressed trial data; plain HTTP clients must use the manifest.

### Reading compressed evidence without a browser

Each compressed viewer, including a compressed rolling viewer, contains an
uncompressed `evidence-manifest.json` at its root. Its `files` object maps each
original logical path to an entry with these fields:

| Field | Meaning |
| --- | --- |
| `path` | Original logical path of the file, relative to the viewer root. |
| `stored` | Exact URL-relative path of the stored file, relative to the manifest URL. It is already percent-encoded; do not encode it again. |
| `encoding` | Storage encoding, `gzip`. |
| `content_type` | Media type of the decoded file, for example `application/json`. |
| `stored_sha256` | SHA-256 of the stored (compressed) bytes. |
| `stored_size_bytes` | Number of stored bytes. |
| `sha256` | SHA-256 of the decoded bytes. |
| `size_bytes` | Number of decoded bytes. |

A file not listed in the manifest remains under its original name.

1. Read `<viewer>/evidence-manifest.json` and select the original logical path.
2. GET the entry's `stored` URL, resolved against the manifest URL.
3. Check the stored bytes' length against `stored_size_bytes` and their SHA-256
   against `stored_sha256`.
4. Gunzip the stored bytes.
5. Check the decoded bytes' length against `size_bytes` and their SHA-256 against
   `sha256`, then use the decoded file as `content_type`.

```python
import gzip
import hashlib
import json
from urllib.parse import quote, urljoin
from urllib.request import urlopen


manifest_url = "https://example.com/project/reports/1.2.3/evidence-manifest.json"
with urlopen(manifest_url) as response:
    files = json.load(response)["files"]


def read_evidence(path):
    entry = files.get(path)
    if entry is None:
        with urlopen(urljoin(manifest_url, quote(path, safe="/"))) as response:
            return response.read()
    if entry["encoding"] != "gzip":
        raise ValueError("Unsupported evidence encoding")
    with urlopen(urljoin(manifest_url, entry["stored"])) as response:
        stored = response.read()
    if (
        len(stored) != entry["stored_size_bytes"]
        or hashlib.sha256(stored).hexdigest() != entry["stored_sha256"]
    ):
        raise ValueError("Stored evidence failed verification")
    decoded = gzip.decompress(stored)
    if (
        len(decoded) != entry["size_bytes"]
        or hashlib.sha256(decoded).hexdigest() != entry["sha256"]
    ):
        raise ValueError("Decoded evidence failed verification")
    return decoded
```

Publishing the same version again replaces that version's directory with the
newer run, even when the version is protected. A link to a specific run in the
replaced version then no longer opens that earlier run.

The [versioned report publishing example](versioned-reports/index.html) renders fixture runs through consecutive publications, retention, and protected versions.
