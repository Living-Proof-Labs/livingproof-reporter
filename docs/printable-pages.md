# Printable run pages

Status: prototype, built in CI only. The layout and the file names below can
change before they are published as a contract.

Each run in a published report can have a printable page at
`<report>/print/<run-id>/index.html`. It is a static HTML file. **It renders
completely without JavaScript.** Every verdict, finding, run detail, file link
and the Provenance is in the HTML itself, so chat bots, `curl`, screen
readers and printers can read it.

The same step also writes `run/<run-id>/index.html`. That is the page the
interactive report opens for a run. The saved decision, trial, environment
and revision, metrics, notes and the fixture-evidence caveat are in the HTML,
with the viewer's scripts and styles still attached. `runs/<run-id>/run.json`
stays the manifest; these pages do not go in that folder. The report index
lists every run, with its id, trial name, verdict and started time (written
out, with the zone), and links to `run/<run-id>/` and `print/<run-id>/`.
That list is in the HTML for a reader that does not run JavaScript. A
browser that does hides it before the first paint and draws the history
view instead. A run page links back to the index and to the previous and
next run by start time. It does not repeat the whole list. An old `#run=<id>` link redirects
there when the page exists. A report assembled without this step has neither
folder, and the viewer keeps the `#run=` addresses.

## What is on the page

The page is the run page of the live viewer, drawn with print media emulated
and saved without its scripts. The viewer's own code and `style.css` define
the layout, so the printable page and the interactive page stay in step.

- **Order:** Summary first, then every evaluator open with its checks,
  settings, findings and evidence files, then Run details, Similar runs, Files
  and the Full lossless report. Provenance comes last, with full digests.
- **Light only:** the page is light even on a dark system. On paper it fits A4
  and US Letter.
- **Paths and links:** each file shows its stored path under its label. Links
  to other sites print their URL after the link text.
- **`run.json`:** linked, not inlined.
- **Times:** fixed in UTC at build time and labelled "UTC". Relative times
  such as "5 days ago" are left out because they go stale.
- **Evaluator views:** views run in sandboxed frames, so nothing they draw
  reaches the saved page. In their place the page shows one line, then the
  evaluator's stored fields as text.
- **Binary files:** a file a reader cannot open in the page gets a short
  plain-text hint after its path, saying what it is and how to read it. The
  hints come from a small table in `tools/printable/formats.mjs`, keyed by file
  extension with the stored media type as a fallback. It covers MCAP ("MCAP
  robot recording, readable with the mcap Python package"), MP4 and WebM.
  Nothing in it is specific to an evaluator.

## Finding the printable pages without JavaScript

`<report>/print/index.html` lists every run that has a printable page, with
no scripts. Runs are grouped by scenario, in the viewer's words, newest first.
Each reads "Run on 11 Dec", with the time added when two runs of a scenario
share a day, followed by the verdict as stored. Dates and times are in UTC.
Each entry links to that run's page. The list shows no ids or digests.

The step also adds two things to the report's own `index.html`, in plain HTML,
so a plain fetch of the report finds the printable version without running
JavaScript:

- a small "Printable version for reading without JavaScript" link under the
  header text;
- a `link` element in the head with `rel="alternate"` and `type="text/html"`,
  pointing at `print/`.

The step adds both only after `print/index.html` is written. A report
assembled without the step has neither, never a link that leads nowhere.
Running the step again replaces them rather than adding more.

The report's `index.html`, `print/index.html` and every run page carry the
same small "reading this report" nav. Its links are defined in one place,
`tools/printable/readers.mjs`; a link added to `SHARED` there appears on every
kind of page.

The interactive run page shows a **Printable version** link in its Summary,
and each History row shows **Printable**. The viewer shows those links only
for runs listed in `print/index.json`, which the CI step writes last. A report
assembled without the step has no list and so shows no links, never a link
that leads nowhere.

## How it is built

`livingproof-reporter assemble` does not write printable pages and needs no
browser. A separate CI step runs after it:

```sh
tools/printable/prerender.sh <assembled report dir> [<report dir> ...]
```

The step serves the report on loopback and loads each run in headless Chrome
over the DevTools protocol. It saves the drawn page, removes scripts and
controls, and rewrites links so they work from `print/<run-id>/`. Then it
writes `print/index.json` and `print/index.html`, and last it adds the
printable link to the report's `index.html`. It needs:

- Node 20 or later, with no npm packages;
- Google Chrome or Chromium.

GitHub's `ubuntu-24.04` runners ship both. In CI (`CI=true`) a missing Chrome
fails the step; elsewhere the step is skipped with a note.

Running `assemble` again over the same output replaces the report and drops
its `print/` folder. Run the step again after each assemble.

This repository runs the step in `task manual:build` for every system-test
example and gallery report, so each published report has printable pages.
`task report:printable -- <report dir>` runs it by hand.

### Timing

Measured with one Chrome per report (Chrome 157, 8 cores):

- Chrome start: about 0.3 s, once per report.
- Each run: about 0.28 s (median; max 0.58 s). The step waits until the
  viewer's own data reads finish, so Similar runs is complete.
- The 24-run history example: about 7 s, against 0.3 s for `assemble`
  alone.

A run the viewer cannot show, for example one in a dropped format, gets no
page and is left out of `print/index.json`, with a note on stderr. A load
that stalls is retried twice before the step fails.

A page is saved only when every data read the viewer made for it succeeded:
`index.json`, the run's files, `evaluators/views.json` and the evaluator
results. A read that fails counts as a failed attempt, even when the viewer
carries on and draws a page without it. That covers a dropped connection, an
error status for a file the report has, or a "Failed to fetch" error the
viewer shows in its own error messages. Stored evidence that quotes such a
message, for example in a finding, is page content and does not count. A 404 for a file the report does not have, such as
`evaluators/views.json` in a report without views, is not a failure. A failed
attempt is retried twice. If the reads still fail, the run gets no page and is
left out of `print/index.json`, with a warning on stderr. In CI (`CI=true`)
the step then exits 1, as it does when Chrome is missing, so the build fails.
Elsewhere it exits 0. The step refuses an `index.json` whose
run ids are not lowercase UUIDv7, the pattern `assemble` enforces, before it
writes anything.

## Running it in your own CI

Run the step from this repository at the same release tag as the
`livingproof-reporter` you assemble with. The prerender waits for a signal
that the viewer of that release sends.

```yaml
- name: Assemble the report
  run: livingproof-reporter assemble --results-dir results --output report
- name: Get the printable-page step
  uses: actions/checkout@v4
  with:
    repository: Living-Proof-Labs/livingproof-reporter
    ref: v<the livingproof-reporter version you installed>
    path: .livingproof-reporter
    sparse-checkout: tools/printable
    persist-credentials: false
- name: Write printable pages
  run: .livingproof-reporter/tools/printable/prerender.sh report
```

If you use Report Action, add the last two steps after it, pointed at the
directory it assembled and before it is uploaded. On a runner without Chrome,
install Chrome or Chromium first, or pass its path with `--chrome` to
`tools/printable/prerender.mjs`. To print published URLs after in-report
links, pass `--site-url <published report URL>` to `prerender.mjs`.

## Known limits

- Evaluator views appear as a note and their stored fields, not as the view.
  A view-supplied text summary is a possible later addition.
- The page is a snapshot of one build. A newer viewer redraws the interactive
  page, but the printable page changes only when the step runs again.
- On screen the printable page uses print-sized text, so it reads smaller
  than the live page.
- Compare and History pages have no printable version yet;
  `print/index.html` lists the runs instead.
