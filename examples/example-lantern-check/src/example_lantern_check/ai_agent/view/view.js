// SPDX-License-Identifier: Apache-2.0
(() => {
  "use strict";
  const protocol = "livingproof-view/1";
  const panel = document.getElementById("view");
  const launch = document.getElementById("launch");
  const unavailable = document.getElementById("launch-unavailable");
  let initialized = false;

  function setLaunch(pageUrl) {
    launch.removeAttribute("href");
    launch.hidden = true;
    unavailable.hidden = false;
    if (typeof pageUrl !== "string") return;
    let report;
    try {
      report = new URL(pageUrl);
    } catch {
      return;
    }
    // This example is for the public gallery. Do not copy local or private
    // addresses, credential fields, or query parameters into a chat prompt.
    if (report.origin !== "https://docs.livingprooflabs.com"
        || !report.pathname.startsWith("/livingproof-reporter/gallery/")
        || report.username || report.password) return;
    const run = new URLSearchParams(report.hash.slice(1)).get("run");
    if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(run ?? "")) return;
    report.search = "";
    report.hash = "run=" + run;
    const chat = new URL("https://chatgpt.com/");
    chat.searchParams.set("q", "Help me evaluate this robot run: " + report.href);
    launch.href = chat.href;
    launch.hidden = false;
    unavailable.hidden = true;
  }

  function send(type, fields = {}) {
    window.parent.postMessage({ protocol, type, ...fields }, "*");
  }

  function sendHeight(type) {
    send(type, { height: Math.ceil(panel.getBoundingClientRect().bottom) });
  }

  function applyTheme(theme) {
    if (!theme) return;
    const style = document.documentElement.style;
    const tokens = theme.tokens || {};
    for (const name of ["text", "muted", "font"]) {
      if (typeof tokens[name] === "string") style.setProperty("--" + name, tokens[name]);
    }
    document.documentElement.style.colorScheme = theme.scheme === "dark" ? "dark" : "light";
  }

  window.addEventListener("message", (event) => {
    const message = event.data;
    if (event.source !== window.parent || message?.protocol !== protocol) return;
    if (message.type === "init") {
      applyTheme(message.theme);
      setLaunch(message.page_url);
      initialized = true;
      sendHeight("rendered");
    } else if (message.type === "page" && initialized) {
      setLaunch(message.page_url);
    } else if (message.type === "theme") {
      applyTheme(message.theme);
    }
  });
  new ResizeObserver(() => {
    if (initialized) sendHeight("resize");
  }).observe(panel);
  send("ready");
})();
