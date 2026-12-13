// SPDX-License-Identifier: Apache-2.0
(() => {
  "use strict";
  const protocol = "livingproof-view/1";
  const panel = document.getElementById("view");
  const chatgpt = document.getElementById("chatgpt");
  const claude = document.getElementById("claude");
  const grok = document.getElementById("grok");
  const antigravity = document.getElementById("antigravity");
  const providers = [chatgpt, claude, grok, antigravity];
  const copyPanel = document.getElementById("antigravity-copy");
  const promptField = document.getElementById("review-prompt");
  const copyButton = document.getElementById("copy-prompt");
  const copyStatus = document.getElementById("copy-status");
  const localNote = document.getElementById("local-note");
  const unavailable = document.getElementById("launch-unavailable");
  let initialized = false;
  let printableUrl;

  function setLaunch(pageUrl) {
    for (const link of providers) {
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
    }
    copyPanel.hidden = true;
    promptField.value = "";
    copyStatus.textContent = "";
    unavailable.hidden = false;
    localNote.hidden = true;
    if (typeof pageUrl !== "string") return;
    let report;
    try {
      report = new URL(pageUrl);
    } catch {
      return;
    }
    const publicGallery = report.origin === "https://docs.livingprooflabs.com"
      && report.pathname.startsWith("/livingproof-reporter/gallery/");
    // Loopback is an explicit local preview: the reviewer can exercise the
    // chat handoff even though the assistant cannot open the report itself.
    const loopback = ["http:", "https:"].includes(report.protocol)
      && ["localhost", "127.0.0.1", "[::1]"].includes(report.hostname);
    if ((!publicGallery && !loopback) || report.username || report.password) return;
    const run = new URLSearchParams(report.hash.slice(1)).get("run");
    if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(run ?? "")) return;
    report.search = "";
    report.hash = "run=" + run;
    // Use the host's advertised printable page only if it belongs to this run.
    const expectedPrint = new URL("print/" + encodeURIComponent(run) + "/", report);
    const reviewUrl = printableUrl === expectedPrint.href ? expectedPrint : report;
    const prompt = "Help me evaluate this robot run: " + reviewUrl.href;
    for (const [link, address] of [
      [chatgpt, "https://chatgpt.com/"],
      [claude, "https://claude.ai/new"],
      [grok, "https://grok.com/"],
    ]) {
      const chat = new URL(address);
      chat.searchParams.set("q", prompt);
      link.href = chat.href;
    }
    antigravity.href = "https://antigravity.google.com/remote/";
    promptField.value = prompt;
    copyPanel.hidden = false;
    for (const link of providers) link.removeAttribute("aria-disabled");
    unavailable.hidden = true;
    localNote.hidden = !loopback;
  }

  for (const link of providers) {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      if (link.hasAttribute("href")) send("open", { url: link.href });
    });
  }

  copyButton.addEventListener("click", async (event) => {
    if (!event.isTrusted || copyPanel.hidden || !promptField.value) return;
    const prompt = promptField.value;
    let copied = false;
    try {
      await navigator.clipboard.writeText(prompt);
      copied = true;
    } catch {
      // A sandboxed document may lack the async clipboard API. Use the user's
      // click to copy the selected field instead of loosening iframe permissions.
      if (promptField.value !== prompt || copyPanel.hidden) return;
      promptField.focus();
      promptField.select();
      try {
        copied = document.execCommand("copy");
      } catch {
        // Leave the field selected for the reader to copy manually.
      }
    }
    if (promptField.value !== prompt || copyPanel.hidden) return;
    if (copied) copyButton.focus();
    copyStatus.textContent = copied
      ? "Copied. Paste it into Antigravity Remote."
      : "Automatic copy is unavailable. Copy the selected prompt.";
  });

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
      printableUrl = message.printable_url;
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
