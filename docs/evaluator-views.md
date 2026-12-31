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
evaluator id that a run listed in `index.json` stores and an installed package
registers, it copies that package's `view/` folder to `evaluators/<id>/view/`
in the assembled folder, and lists every copied file's SHA-256 in
`evaluators/views.json`:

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
  `index.html`, a page without the policy element, an SVG, XHTML or XML file, or a view over 5 MB stops the
  assembly with an error.

## Serve

`livingproof report serve` loads views the same way assembly does: it calls
the same code for the evaluators that the runs listed in `index.json` store,
and answers `evaluators/views.json` and `evaluators/<id>/view/*` from the
installed packages, from memory. The results folder is not copied into and not
read for those paths: a `views.json` or view files placed in a results folder
are answered with 404, so results data can never supply a view. Every other
file is served from the results folder as before (including direct requests to
files under `runs/` if an unlisted run remains on disk). On non-conforming
folders, `serve` ignores invalid or symlinked `index.json` / `runs/` entries
and falls back to no views if `index.json` cannot be read, whereas `assemble`
refuses non-conforming folders. A view that fails the checks above stops
`serve` at start, as it stops assembly.

## Sandbox

The panel loads `evaluators/<id>/view/index.html` in an `<iframe>` with
`sandbox="allow-scripts"` and `referrerpolicy="no-referrer"`. There is no
`allow-same-origin`, so the view runs with an opaque origin and cannot reach the
page around it, its storage or cookies. There is no `allow-popups`,
`allow-top-navigation`, `allow-forms` or `allow-modals` either, so the frame
cannot open a tab, navigate the report or submit a form itself. (A tab a frame
opens can run at the report's own origin with the report as its opener, and
from there change the report. Links go through the reporter instead; see
[Opening links](#opening-links).)

Every page in the view is served at the report's origin, where this frame's
policy does not apply if someone opens its address directly. So every `.html`
and `.htm` file in `view/`, not only `index.html`, must carry the policy
element before any script, and assembly refuses `.svg`, `.xhtml`, `.xml` and
`.xsl` files, which can run script but cannot carry the element. Ship images
as PNG, JPEG, WebP or GIF, or draw SVG in the view's script.

Each page must carry this element before any script, exactly:

```html
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self'; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'">
```

The view can load its own files and the run's images and video by URL, and
nothing from anywhere else. It cannot use `fetch`; it asks the reporter for
file text instead (see `read` below). Do not loosen the policy to open links:
leave `connect-src`, `frame-src` and `form-action` as they are, and do not
relax `default-src`.

## Opening links

A view cannot open a tab itself. It posts `{protocol: "livingproof-view/1",
type: "open", url: "https://..."}` to the reporter, normally from a click
handler, and the reporter opens it. The reporter:

- accepts the message only from that view's own frame;
- accepts only an absolute `https:` address (`http:` only for `localhost`,
  `127.0.0.1` and `[::1]`), with no user name or password, at most 2048
  characters. It ignores anything else without a reply;
- refuses addresses on the report's own origin, except the report page itself
  (the `page_url` without the anchor), so a view cannot open its own files or
  other pages at the report's origin;
- opens the tab with `window.open(url, "_blank", "noopener,noreferrer")` and
  clears its `opener`, so the new tab has no connection to the report.

A click inside the frame gives the report page the user activation the browser
needs, so the tab opens. If the reader's click is no longer fresh (the view asks
later, from a timer or a loaded file), the reporter does not open a tab. It
shows a link of its own under the view ("Open link to <host>") that the reader
can click. Draw links as ordinary anchors, send `open` from their click
handler, and call `preventDefault`:

```js
link.addEventListener("click", (event) => {
  event.preventDefault();
  parent.postMessage({ protocol: "livingproof-view/1", type: "open", url }, "*");
});
```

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

| `read` | `id`, `path` | Asks for the text of one run file by its run path. |
| `open` | `url` | Asks the reporter to open a link in a new tab (see [Opening links](#opening-links)). |
| `error` | `message` | The view cannot draw this result. The reporter falls back to the generic display. |

Report the height of the content itself, such as the bottom of the view's main element, not the document or `window.innerHeight`: the frame is already that tall, so those values can only grow. Send `resize` whenever the content changes size, smaller or larger, and keep the view from scrolling.

From the reporter:

| `type` | Fields | Meaning |
| --- | --- | --- |
| `init` | `result`, `files`, `theme`, `page_url` | Sent after `ready`. `result` is the stored evaluator result, as stored. `files` lists the run files the view may use: `path`, `url`, `role`, `mediaType`, `sha256`. `page_url` is optional (see below). |
| `page` | `page_url` | Sent when the address of the report page changes while the view is open. `page_url` is left out when the page has no web address. |
| `file` | `id`, `path`, `ok`, `text` or `error` | The answer to a `read`. |
| `theme` | `theme` | Sent when the reader changes the page theme. |

`files` holds the files the run lists with this evaluator as their `producer`
(its results and anything under `evaluators/<id>/output/`) and the files its result names as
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

The five-second wait starts when the panel is attached to the page. The view has another five seconds after its first `ready` message, and after the last allowed file read it is waiting for completes. While allowed file reads are in progress, the reporter waits, up to 15 seconds after the view was mounted. If the view does not send `rendered` in time, or sends `error`, the reporter removes the frame and shows the generic display with a short note.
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
  an evaluator id that a run listed in `index.json` stores and an installed package
  registers. An installed view nobody stored a result for is not copied.
- **The policy element is required, not injected.** Assembly refuses an
  `index.html` without the exact element. Injecting it would change a file the
  evaluator wrote and hide a missing policy from its author.
- **URLs only, no inlined output.** The first message carries the file list
  with URLs and digests; text comes by `read`. Inlining small files would
  need a size rule and duplicate what `read` does.
- **Package data rule.** See [Shipping a view](#shipping-a-view).
- **Links go through the reporter.** The sandbox is `allow-scripts` only. A
  frame that could open its own tabs could open a page of the view at the
  report's origin, with the report as its opener, and change the report, so the
  frame has no `allow-popups`. A view asks with an `open` message instead, and
  the reporter opens only the addresses listed under
  [Opening links](#opening-links), with no opener.
- **Every page in a view carries the policy.** Not only `index.html`. Types that
  cannot carry it (`.svg`, `.xhtml`, `.xml`, `.xsl`) are refused, which is the
  simpler of refusing them or serving them without the policy.
- **Page address for the view.** `page_url` and the `page` message, as above,
  with web addresses only.
