# Evaluator views

Status: prototype. The contract below can change before it is published.

An evaluator can ship its own report view: a small static web page that draws
that evaluator's result in its panel on the run page. The reporter keeps its
generic display of every stored field beside the view, and shows that display
on its own when there is no view or the view fails, so no stored data drops
out of the page.

The reference is Example Lantern Check in `examples/example-lantern-check/`.
It is example data: a made-up evaluator that checks nothing and is never
published.

## Shipping a view

A real evaluator ships its built view **inside its own installed package**,
not as a separate view package. The rule: the view is the folder
`<package>/view/` of the evaluator's own Python package, shipped as package
data, with `index.html` at `view/index.html`, and registered by an entry point
that names that same package. The reporter finds it only through the entry
point, reads it with `importlib.resources`, and never from a path the results
name.

1. Build the view as static files: `index.html` plus its scripts, styles and
   any other assets, in a folder named `view` inside the evaluator's Python
   package. Ship it as package data.
2. Register it with an entry point in the group `livingproof.evaluator_views`.
   The entry point's name is the evaluator id as the results store it, and its
   value is the package that holds `view/`:

   ```toml
   [project.entry-points."livingproof.evaluator_views"]
   example-lantern-check = "example_lantern_check"
   ```

3. Put the reporter's Content-Security-Policy `<meta>` element in
   `index.html`, before any script (see [Sandbox](#sandbox)).

## Assembly

`livingproof report assemble` looks at the installed packages only. For each
evaluator id that a run stores and an installed package registers, it copies
that package's `view/` folder to `evaluators/<id>/view/` in the assembled
folder, and lists every copied file's SHA-256 in `evaluators/views.json`:

```json
{
  "format": "livingproof-evaluator-views/0",
  "views": {
    "example-lantern-check": {
      "entry": "evaluators/example-lantern-check/view/index.html",
      "package": "example-lantern-check",
      "version": "0.1.0",
      "files": {"index.html": "<sha256>", "view.css": "<sha256>", "view.js": "<sha256>"}
    }
  }
}
```

- A name stored in the results never becomes a path, and nothing from the
  results folder is copied as a view. An evaluator that is not installed gets
  the generic display.
- Ids must be plain names (lower case letters, digits, `.`, `_` and `-`).
- Dotfiles, `__pycache__` and `.py` files are left out. A symlink, a missing
  `index.html`, a missing policy element or a view over 5 MB stops the
  assembly with an error.

## Serve

`livingproof report serve` loads views the same way assembly does: it calls
the same code for the evaluators that the served runs store, and answers
`evaluators/views.json` and `evaluators/<id>/view/*` from the installed
packages, from memory. The results folder is not copied into and not read for
those paths: a `views.json` or view files placed in a results folder are
answered with 404, so results data can never supply a view. Every other file is
served from the results folder as before. A view that fails the checks above
stops `serve` at start, as it stops assembly.

## Sandbox

The panel loads `evaluators/<id>/view/index.html` in an `<iframe>` with
`sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox"` and
`referrerpolicy="no-referrer"`. There is no `allow-same-origin`, so the view
runs with an opaque origin and cannot reach the page around it, its storage
or cookies. There is no `allow-top-navigation`, `allow-forms` or
`allow-modals` either.

A view can open a link in a new tab, from a click or tap in the view: an
`<a href="https://..." target="_blank" rel="noopener noreferrer">` or
`window.open`. `allow-popups-to-escape-sandbox` makes that tab an ordinary,
unsandboxed page, which a link to another site needs to work, and it has no
connection to the report: with `noopener`, and no `allow-same-origin` on the
opener, it cannot reach back, and the view still cannot navigate or replace
the report itself. The policy below does not limit links or `window.open`
(`default-src` does not cover navigation), so a view decides what to link to.
`form-action 'none'` still stops forms. Give such links `rel="noopener
noreferrer"`, and keep to links the reader can see and expect. The view's `index.html` must carry this element before any script, exactly:

```html
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self'; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'">
```

The view can load its own files and the run's images and video by URL, and
nothing from anywhere else. It cannot use `fetch`; it asks the reporter for
file text instead (see `read` below). The policy needs no change to open links:
leave `connect-src`, `frame-src` and `form-action` as they are, and do not add
`navigate-to` or relax `default-src`.

## Messages

All messages are plain objects with `protocol: "livingproof-view/1"` and a
`type`. The reporter posts to the frame with target origin `*` (the frame's
origin is opaque) and accepts only messages whose source is that frame.

From the view:

| `type` | Fields | Meaning |
| --- | --- | --- |
| `ready` | | The view has loaded and is listening. |
| `rendered` | `height` | The view has drawn the result. The reporter closes the "All stored fields" section and sizes the frame. |
| `resize` | `height` | The view's height changed. Heights are clamped to 80 to 4000 px. |

Report the height of the content itself, such as the bottom of the view's main element, not the document or `window.innerHeight`: the frame is already that tall, so those values can only grow. Send `resize` whenever the content changes size, smaller or larger, and keep the view from scrolling.
| `read` | `id`, `path` | Asks for the text of one run file by its run path. |
| `error` | `message` | The view cannot draw this result. The reporter falls back to the generic display. |

From the reporter:

| `type` | Fields | Meaning |
| --- | --- | --- |
| `init` | `result`, `files`, `theme`, `page_url` | Sent after `ready`. `result` is the stored evaluator result, as stored. `files` lists the run files the view may use: `path`, `url`, `role`, `mediaType`, `sha256`. `page_url` is optional (see below). |
| `page` | `page_url` | Sent when the address of the report page changes while the view is open. `page_url` is left out when the page has no web address. |
| `file` | `id`, `path`, `ok`, `text` or `error` | The answer to a `read`. |
| `theme` | `theme` | Sent when the reader changes the page theme. |

`files` holds the files the run lists for this evaluator (its results and
anything under `evaluators/<id>/output/`) and the files its result names as
`inputs`, matched by digest. A `read` for any other path is refused.

`page_url` is the full address of the page around the view as it is right now,
including the anchor that names the run (`#run=<id>`), so it is the exact link
to this run that a reader could share. A sandboxed view cannot read it itself.
It is present only when the page has an `http:` or `https:` address, with any
user name and password removed. A report opened from a file has no link to
follow, so the field is left out and a view should say so rather than invent
one. Read it from `init` and from every `page` message, and use it when the
reader acts, not from a copy made earlier. The field and the `page` message are
additive: a view that ignores them keeps working, and `livingproof-view/1` is
unchanged for views written before.

`theme` is `{"scheme": "light" | "dark", "tokens": {...}}`, with the page's
`bg`, `surface`, `text`, `muted`, `border`, `link`, `pass`, `fail`,
`inconclusive` colours and its `font`.

## Fallback

If the view does not send `rendered` within 5 seconds, or sends `error`, the
reporter removes the frame and shows the generic display with a short note.
While the view is loading, the generic display is open. After the view draws,
the generic display stays in the page as a closed "All stored fields" section.

## Contract decisions

Each open question from the first draft, and how it is settled.

- **Serve loads views like assembly.** One function builds the view files for
  both, from installed packages. See [Serve](#serve).
- **No checksum check in the viewer.** `views.json` lists a SHA-256 per file,
  written when the files are copied or built. The viewer does not check them
  before it loads the view: the frame loads its files by relative URL, so
  checking would mean fetching every file and re-hosting it as a blob, which
  breaks relative assets and the `'self'` policy. The listing is for audit, and
  the files cannot differ from the listing between assembly and the browser
  because nothing but the assembly writes them (and `serve` reads installed
  packages directly). Revisit if views are ever fetched from elsewhere.
- **5 MB limit stays.** A view is a small page. A larger one stops assembly
  with an error, and nothing argued for raising it.
- **Only evaluators with stored results.** A view is copied or served only for
  an evaluator id that a run in the report stores and an installed package
  registers. An installed view nobody stored a result for is not copied.
- **The policy element is required, not injected.** Assembly refuses an
  `index.html` without the exact element. Injecting it would change a file the
  evaluator wrote and hide a missing policy from its author.
- **URLs only, no inlined output.** The first message carries the file list
  with URLs and digests; text comes by `read`. Inlining small files would
  need a size rule and duplicate what `read` does.
- **Package data rule.** See [Shipping a view](#shipping-a-view).
- **New tabs from a view.** The sandbox adds `allow-popups` and
  `allow-popups-to-escape-sandbox`, because a link that opens in a sandboxed tab
  would load its target sandboxed and mostly broken. Top navigation, same
  origin, forms and modals stay off, so a view still cannot read or change the
  report. The cost: a view can open any web address in a new tab, on a click.
  A reporter-run allow-list would be narrower, and can be added later without
  changing messages, if needed.
- **Page address for the view.** `page_url` and the `page` message, as above,
  with web addresses only.
