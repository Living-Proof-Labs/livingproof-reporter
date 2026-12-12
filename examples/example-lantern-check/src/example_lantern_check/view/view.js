// SPDX-License-Identifier: Apache-2.0
// Example Lantern Check view. Example data: a made-up evaluator view that
// shows the reporter's view contract (docs/evaluator-views.md). It draws with
// textContent and DOM calls only, and reaches run files only through the
// reporter: file text by a "read" message, media by the URLs it was given.
"use strict";
(function () {
  const PROTOCOL = "livingproof-view/1";
  const SVG = "http://www.w3.org/2000/svg";
  const root = document.getElementById("view");
  let files = [];
  let nextId = 1;
  const pending = new Map();

  function send(message) {
    message.protocol = PROTOCOL;
    window.parent.postMessage(message, "*");
  }

  // The content's own height: the bottom of <main>, not the document or the
  // frame's viewport, so the frame can shrink as well as grow.
  function height() {
    const main = document.getElementById("view");
    return Math.ceil(main.getBoundingClientRect().bottom + window.scrollY);
  }

  let sent = -1;
  function sendHeight(type) {
    const now = height();
    if (type === "resize" && now === sent) return;
    sent = now;
    send({ type: type, height: now });
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function applyTheme(theme) {
    if (!theme || typeof theme !== "object") return;
    for (const [name, value] of Object.entries(theme.tokens || {})) {
      if (/^[a-z-]+$/.test(name) && typeof value === "string") {
        document.documentElement.style.setProperty("--" + name, value);
      }
    }
    document.documentElement.style.colorScheme = theme.scheme === "dark" ? "dark" : "light";
    document.documentElement.dataset.scheme = theme.scheme === "dark" ? "dark" : "light";
  }

  function fileUrl(path) {
    const file = files.find((item) => item.path === path);
    return file ? file.url : null;
  }

  function read(path) {
    return new Promise(function (resolve, reject) {
      const id = nextId++;
      pending.set(id, { resolve: resolve, reject: reject });
      send({ type: "read", id: id, path: path });
    });
  }

  function header(result, line) {
    const title = (result.descriptor && result.descriptor.title) || "Example Lantern Check";
    root.appendChild(el("h2", null, title));
    root.appendChild(el("span", "tag", "Example data \u2014 a made-up evaluator view"));
    if (line) root.appendChild(el("p", null, line));
  }

  function renderLamps(result, payload) {
    header(result, payload.note);
    const list = el("ul", "lamps");
    for (const lamp of payload.lamps || []) {
      const state = ["lit", "out", "unknown"].includes(lamp.state) ? lamp.state : "unknown";
      const item = el("li", "lamp " + state);
      item.appendChild(el("i"));
      item.appendChild(el("span", null, lamp.label + " \u00b7 " + state));
      list.appendChild(item);
    }
    root.appendChild(list);
  }

  async function renderTimeline(result, payload) {
    header(result, payload.note);
    const stored = JSON.parse(await read(payload.events_file));
    const events = Array.isArray(stored.events) ? stored.events : [];
    const box = el("section", "replay");
    box.setAttribute("aria-label", "Replay of the example events");
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 100 50");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Fictional path of the example events");
    const path = document.createElementNS(SVG, "polyline");
    path.setAttribute("points", events.map((e) => e.x + "," + e.y).join(" "));
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", "var(--border)");
    path.setAttribute("stroke-width", "1.2");
    svg.appendChild(path);
    const walked = document.createElementNS(SVG, "polyline");
    walked.setAttribute("fill", "none");
    walked.setAttribute("stroke", "var(--link)");
    walked.setAttribute("stroke-width", "1.6");
    svg.appendChild(walked);
    const dot = document.createElementNS(SVG, "circle");
    dot.setAttribute("r", "2.2");
    dot.setAttribute("fill", "var(--link)");
    svg.appendChild(dot);
    box.appendChild(svg);
    const slider = el("input");
    slider.type = "range";
    slider.min = "0";
    slider.max = String(Math.max(events.length - 1, 0));
    slider.step = "1";
    slider.value = "0";
    slider.setAttribute("aria-label", "Replay position");
    box.appendChild(slider);
    const now = el("p", "now");
    box.appendChild(now);
    const list = el("ol", "events");
    const items = events.map(function (event) {
      const item = el("li", null, event.t.toFixed(1) + " s \u00b7 " + event.label);
      list.appendChild(item);
      return item;
    });
    box.appendChild(list);
    root.appendChild(box);
    function show(index) {
      const event = events[index];
      if (!event) return;
      dot.setAttribute("cx", String(event.x));
      dot.setAttribute("cy", String(event.y));
      walked.setAttribute("points", events.slice(0, index + 1).map((e) => e.x + "," + e.y).join(" "));
      now.textContent = "";
      now.appendChild(el("span", "t", event.t.toFixed(1) + " s  "));
      now.appendChild(document.createTextNode(event.label));
      slider.setAttribute("aria-valuetext", event.t.toFixed(1) + " seconds, " + event.label);
      items.forEach(function (item, at) {
        item.className = at === index ? "is-now" : at > index ? "is-later" : "";
      });
    }
    slider.addEventListener("input", function () {
      show(Number(slider.value));
    });
    show(0);
  }

  function renderMedia(result, payload) {
    header(result, payload.note);
    const grid = el("div", "frames");
    for (const frame of payload.frames || []) {
      const url = fileUrl(frame.path);
      if (url === null) continue;
      const figure = el("figure");
      const img = el("img");
      img.src = url;
      img.alt = frame.caption || frame.path;
      figure.appendChild(img);
      figure.appendChild(el("figcaption", null, frame.caption || frame.path));
      grid.appendChild(figure);
    }
    root.appendChild(grid);
    const clip = payload.clip && fileUrl(payload.clip.path);
    if (clip) {
      const figure = el("figure", "clip");
      const video = el("video");
      video.src = clip;
      video.controls = true;
      video.muted = true;
      video.preload = "metadata";
      video.setAttribute("aria-label", payload.clip.caption || "Example clip");
      figure.appendChild(video);
      figure.appendChild(el("figcaption", null, payload.clip.caption || payload.clip.path));
      root.appendChild(figure);
    }
  }

  let pageUrl = null;

  // The reporter tells the view the address of the page around it (`page_url`,
  // only when it is a web address). The frame cannot open tabs itself, so a
  // click on the link asks the reporter to open it: {type: "open", url}.
  function runLink() {
    let line = root.querySelector(".runlink");
    if (!line) {
      line = el("p", "runlink");
      root.appendChild(line);
    }
    line.textContent = "";
    if (typeof pageUrl === "string" && /^https?:\/\//.test(pageUrl)) {
      const link = el("a", null, "Open this run in a new tab");
      link.href = pageUrl;
      link.addEventListener("click", function (event) {
        event.preventDefault();
        send({ type: "open", url: pageUrl });
      });
      line.appendChild(link);
      line.appendChild(el("span", "muted", " \u00b7 " + pageUrl));
    } else {
      line.appendChild(el("span", "muted", "No link to this run: the report was not opened from a web address."));
    }
  }

  async function render(result) {
    root.textContent = "";
    const payload = (result && result.payload) || {};
    if (payload.kind === "timeline") {
      await renderTimeline(result, payload);
    } else if (payload.kind === "media") {
      renderMedia(result, payload);
    } else if (payload.kind === "lamps") {
      renderLamps(result, payload);
    } else {
      throw new Error("This example view does not draw a payload of kind " + JSON.stringify(payload.kind));
    }
    runLink();
  }

  window.addEventListener("message", function (event) {
    if (event.source !== window.parent) return;
    const message = event.data;
    if (!message || message.protocol !== PROTOCOL) return;
    if (message.type === "init") {
      files = Array.isArray(message.files) ? message.files : [];
      pageUrl = typeof message.page_url === "string" ? message.page_url : null;
      applyTheme(message.theme);
      render(message.result).then(
        function () {
          sendHeight("rendered");
          // Measure again once the browser has laid the result out.
          requestAnimationFrame(function () {
            requestAnimationFrame(function () {
              sendHeight("resize");
            });
          });
        },
        function (error) {
          send({ type: "error", message: String(error && error.message ? error.message : error) });
        },
      );
    } else if (message.type === "theme") {
      applyTheme(message.theme);
    } else if (message.type === "page") {
      pageUrl = typeof message.page_url === "string" ? message.page_url : null;
      if (root.querySelector(".runlink")) runLink();
    } else if (message.type === "file") {
      const waiting = pending.get(message.id);
      if (!waiting) return;
      pending.delete(message.id);
      if (message.ok) waiting.resolve(message.text);
      else waiting.reject(new Error(message.error || "The reporter did not pass that file."));
    }
  });
  new ResizeObserver(function () {
    sendHeight("resize");
  }).observe(document.getElementById("view"));
  window.addEventListener("resize", function () {
    sendHeight("resize");
  });
  send({ type: "ready" });
})();
