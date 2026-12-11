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

## Sandbox

The panel loads `evaluators/<id>/view/index.html` in an `<iframe>` with
`sandbox="allow-scripts"` and no `allow-same-origin`, so the view runs with an
opaque origin and cannot reach the page around it, its storage or cookies.
The view's `index.html` must carry this element before any script, exactly:

```html
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; font-src 'self'; connect-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'">
```

The view can load its own files and the run's images and video by URL, and
nothing from anywhere else. It cannot use `fetch`; it asks the reporter for
file text instead (see `read` below).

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
| `init` | `result`, `files`, `theme` | Sent after `ready`. `result` is the stored evaluator result, as stored. `files` lists the run files the view may use: `path`, `url`, `role`, `mediaType`, `sha256`. |
| `file` | `id`, `path`, `ok`, `text` or `error` | The answer to a `read`. |
| `theme` | `theme` | Sent when the reader changes the page theme. |

`files` holds the files the run lists for this evaluator (its results and
anything under `evaluators/<id>/output/`) and the files its result names as
`inputs`, matched by digest. A `read` for any other path is refused.

`theme` is `{"scheme": "light" | "dark", "tokens": {...}}`, with the page's
`bg`, `surface`, `text`, `muted`, `border`, `link`, `pass`, `fail`,
`inconclusive` colours and its `font`.

## Fallback

If the view does not send `rendered` within 5 seconds, or sends `error`, the
reporter removes the frame and shows the generic display with a short note.
While the view is loading, the generic display is open. After the view draws,
the generic display stays in the page as a closed "All stored fields" section.
