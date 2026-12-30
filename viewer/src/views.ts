// SPDX-License-Identifier: Apache-2.0
// Evaluator views: a view an installed evaluator ships, copied at assembly to
// evaluators/<id>/view/ and listed in evaluators/views.json. The panel loads
// it in a sandboxed frame (scripts only, no same origin) and talks to it with
// the small message contract in docs/evaluator-views.md. When there is no
// view, or it does not report back in time, the generic display stays.
// Nothing evaluator-specific lives here. The helpers above mountView use no
// DOM, so tests can load them under Node.

export const VIEW_PROTOCOL = "livingproof-view/1";
// Scripts only. No allow-popups: a tab opened by the frame itself would be
// able to run at the report's origin and reach back into the report. A view that
// wants a link opened asks the reporter with an `open` message instead.
export const VIEW_SANDBOX = "allow-scripts";
export const VIEW_TIMEOUT_MS = 5000;
// A view may wait for run files before it draws. Give those reads more time,
// but never leave a view loading indefinitely.
export const VIEW_MAX_LOAD_MS = 15000;
export const VIEW_MIN_HEIGHT = 80;
export const VIEW_MAX_HEIGHT = 4000;
const READ_LIMIT_BYTES = 5 * 1024 * 1024;
const ID = /^[a-z0-9](?:[a-z0-9._-]{0,98}[a-z0-9])?$/;
const THEME_TOKENS = ["bg", "surface", "text", "muted", "border", "link", "pass", "fail", "inconclusive"];

export interface ViewFile {
  // The path inside the run folder, as run.json lists it.
  path: string;
  url: string;
  role: string | null;
  mediaType: string | null;
  sha256: string | null;
  title: string | null;
  description: string | null;
}

// The frame's address comes from the evaluator id, never from a stored path.
// Null unless views.json lists that id and the id is a plain name.
export function viewEntry(views: unknown, evaluatorId: unknown): string | null {
  if (typeof evaluatorId !== "string" || !ID.test(evaluatorId)) {
    return null;
  }
  const listed = views !== null && typeof views === "object" ? (views as Record<string, unknown>)[evaluatorId] : null;
  if (listed === null || typeof listed !== "object") {
    return null;
  }
  return "evaluators/" + evaluatorId + "/view/index.html";
}

// The run files a view may read: the files the run lists for that evaluator
// (its results and its output files), and the files its result names as
// inputs, matched by digest. Nothing else.
export function viewFiles(
  artifacts: readonly any[],
  evaluatorId: string,
  inputs: readonly { sha256: string | null }[],
  urlOf: (artifact: any) => string,
): ViewFile[] {
  const digests = new Set(inputs.map((input) => input.sha256).filter((sha) => sha !== null));
  const chosen: ViewFile[] = [];
  for (const artifact of artifacts) {
    if (artifact === null || typeof artifact !== "object" || typeof artifact.path !== "string") {
      continue;
    }
    const own = artifact.producer === evaluatorId;
    const read = typeof artifact.sha256 === "string" && digests.has(artifact.sha256);
    if (!own && !read) {
      continue;
    }
    chosen.push({
      path: artifact.path,
      url: urlOf(artifact),
      role: typeof artifact.role === "string" ? artifact.role : null,
      mediaType: typeof artifact.media_type === "string" ? artifact.media_type : null,
      sha256: typeof artifact.sha256 === "string" ? artifact.sha256 : null,
      title: typeof artifact.title === "string" ? artifact.title : null,
      description: typeof artifact.description === "string" ? artifact.description : null,
    });
  }
  return chosen;
}

export function clampHeight(value: unknown): number | null {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return null;
  }
  return Math.min(VIEW_MAX_HEIGHT, Math.max(VIEW_MIN_HEIGHT, Math.ceil(value)));
}

export function viewMessage(data: unknown): Record<string, unknown> | null {
  if (data === null || typeof data !== "object" || Array.isArray(data)) {
    return null;
  }
  const message = data as Record<string, unknown>;
  return message.protocol === VIEW_PROTOCOL && typeof message.type === "string" ? message : null;
}

// The address a view asked the reporter to open, or null when it may not be
// opened. Absolute https only (http only for localhost), no user name or
// password, and nothing on the report's own origin except the report page
// itself: pages under the report's origin can run view code with no sandbox.
export function openableUrl(
  raw: unknown,
  page: { origin: string; pathname: string; search: string },
): string | null {
  if (typeof raw !== "string" || raw.length > 2048) {
    return null;
  }
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.username !== "" || url.password !== "") {
    return null;
  }
  const local = url.hostname === "localhost" || url.hostname === "127.0.0.1" || url.hostname === "[::1]";
  if (url.protocol !== "https:" && !(url.protocol === "http:" && local)) {
    return null;
  }
  if (url.origin === page.origin && (url.pathname !== page.pathname || url.search !== page.search)) {
    return null;
  }
  return url.href;
}

export interface ViewTheme {
  scheme: "light" | "dark";
  tokens: Record<string, string>;
}

function currentTheme(): ViewTheme {
  const style = getComputedStyle(document.documentElement);
  const tokens: Record<string, string> = {};
  for (const name of THEME_TOKENS) {
    const value = style.getPropertyValue("--" + name).trim();
    if (value !== "") {
      tokens[name] = value;
    }
  }
  tokens.font = getComputedStyle(document.body).fontFamily;
  const chosen = document.querySelector<HTMLInputElement>('input[name="theme"]:checked');
  const choice = chosen ? chosen.value : "system";
  const dark = choice === "dark" || (choice !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  return { scheme: dark ? "dark" : "light", tokens: tokens };
}

// The page's own address, so a view can hand the exact link to this run to
// someone else. A sandboxed view cannot read it. Only web addresses count: a
// report opened from a file has no link anyone could follow, and the view is
// told so by the field being absent. Any user name or password is dropped.
export function pageUrl(href: string = window.location.href): string | null {
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    return null;
  }
  url.username = "";
  url.password = "";
  return url.href;
}

const liveFrames = new Set<HTMLIFrameElement>();
let themeWatched = false;

function watchTheme(): void {
  if (themeWatched) {
    return;
  }
  themeWatched = true;
  const post = function (): void {
    const theme = currentTheme();
    for (const frame of liveFrames) {
      if (!frame.isConnected) {
        liveFrames.delete(frame);
        continue;
      }
      frame.contentWindow?.postMessage({ protocol: VIEW_PROTOCOL, type: "theme", theme: theme }, "*");
    }
  };
  document.addEventListener("change", function (event) {
    if ((event.target as HTMLInputElement | null)?.name === "theme") {
      post();
    }
  });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", post);
  // Choosing another run changes the address anchor; every open view hears it.
  window.addEventListener("hashchange", function () {
    const url = pageUrl();
    for (const frame of liveFrames) {
      if (!frame.isConnected) {
        liveFrames.delete(frame);
        continue;
      }
      const message: Record<string, unknown> = { protocol: VIEW_PROTOCOL, type: "page" };
      if (url !== null) {
        message.page_url = url;
      }
      frame.contentWindow?.postMessage(message, "*");
    }
  });
}

// Loads one view into the panel body. `fields` already holds the generic
// display of the stored fields; it stays in the page either way. It is open
// until the view reports that it drew, and open again if the view fails.
export function mountView(options: {
  body: HTMLElement;
  fields: HTMLDetailsElement;
  src: string;
  title: string;
  result: unknown;
  files: ViewFile[];
}): void {
  const { body, fields } = options;
  const frame = document.createElement("iframe");
  frame.className = "eval-view";
  frame.setAttribute("sandbox", VIEW_SANDBOX);
  frame.setAttribute("referrerpolicy", "no-referrer");
  frame.title = options.title;
  frame.src = options.src;
  body.dataset.view = "loading";
  body.insertBefore(frame, fields);
  watchTheme();

  const send = function (message: Record<string, unknown>): void {
    frame.contentWindow?.postMessage({ protocol: VIEW_PROTOCOL, ...message }, "*");
  };
  const fallBack = function (): void {
    if (body.dataset.view === "fallback") {
      return;
    }
    window.clearTimeout(timer);
    window.removeEventListener("message", onMessage);
    liveFrames.delete(frame);
    frame.remove();
    body.querySelector(".eval-view-link")?.remove();
    fields.open = true;
    body.dataset.view = "fallback";
    const note = document.createElement("p");
    note.className = "eval-view-note";
    note.textContent = "The evaluator\u2019s own view did not load, so its stored fields show here.";
    body.insertBefore(note, fields);
  };
  // A view cannot open tabs itself. When it asks the reporter to, the reporter
  // opens the link with no connection back to the report, but only while the
  // reader's click is still fresh. Otherwise the panel shows the link as a
  // button of its own, which the reader can click.
  const openLink = function (raw: unknown): void {
    const target = openableUrl(raw, window.location);
    if (target === null) {
      return;
    }
    const activation = (navigator as Navigator & { userActivation?: { isActive: boolean } }).userActivation;
    if (activation === undefined || activation.isActive) {
      const opened = window.open(target, "_blank", "noopener,noreferrer");
      if (opened !== null) {
        opened.opener = null;
      }
      return;
    }
    body.querySelector(".eval-view-link")?.remove();
    const line = document.createElement("p");
    line.className = "eval-view-note eval-view-link";
    const link = document.createElement("a");
    link.href = target;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "Open link to " + new URL(target).host;
    line.appendChild(link);
    frame.after(line);
  };
  const startedAt = Date.now();
  let initialized = false;
  let activeReads = 0;
  let timer = 0;
  const expire = function (): void {
    if (body.dataset.view !== "loading") {
      return;
    }
    const remaining = VIEW_MAX_LOAD_MS - (Date.now() - startedAt);
    if (activeReads > 0 && remaining > 0) {
      timer = window.setTimeout(expire, remaining);
      return;
    }
    fallBack();
  };
  const restartTimer = function (): void {
    if (body.dataset.view !== "loading") {
      return;
    }
    window.clearTimeout(timer);
    const remaining = VIEW_MAX_LOAD_MS - (Date.now() - startedAt);
    timer = window.setTimeout(expire, Math.max(0, Math.min(VIEW_TIMEOUT_MS, remaining)));
  };
  restartTimer();
  const onMessage = async function (event: MessageEvent): Promise<void> {
    if (event.source !== frame.contentWindow) {
      return;
    }
    const message = viewMessage(event.data);
    if (message === null) {
      return;
    }
    if (message.type === "ready") {
      liveFrames.add(frame);
      if (!initialized) {
        initialized = true;
        restartTimer();
      }
      const init: Record<string, unknown> = { type: "init", result: options.result, files: options.files, theme: currentTheme() };
      const url = pageUrl();
      if (url !== null) {
        init.page_url = url;
      }
      send(init);
    } else if (message.type === "rendered" || message.type === "resize") {
      const height = clampHeight(message.height);
      if (height !== null) {
        frame.style.height = String(height) + "px";
      }
      if (message.type === "rendered" && body.dataset.view === "loading") {
        window.clearTimeout(timer);
        body.dataset.view = "ready";
        // Printing keeps every stored field open.
        fields.open = document.documentElement.dataset.printExpanded === "true";
      }
    } else if (message.type === "read") {
      const file = options.files.find((item) => item.path === message.path);
      if (file === undefined) {
        send({ type: "file", id: message.id, path: message.path, ok: false, error: "Not a file this view may read." });
        return;
      }
      activeReads += 1;
      try {
        const response = await fetch(file.url, { cache: "no-store" });
        if (!response.ok) {
          throw new Error("HTTP " + response.status);
        }
        const text = await response.text();
        if (text.length > READ_LIMIT_BYTES) {
          throw new Error("The file is larger than the view may read.");
        }
        send({ type: "file", id: message.id, path: file.path, ok: true, text: text });
      } catch (err) {
        send({ type: "file", id: message.id, path: file.path, ok: false, error: (err as Error).message });
      } finally {
        activeReads -= 1;
        if (activeReads === 0) {
          restartTimer();
        }
      }
    } else if (message.type === "open") {
      openLink(message.url);
    } else if (message.type === "error") {
      fallBack();
    }
  };
  window.addEventListener("message", onMessage);
}
