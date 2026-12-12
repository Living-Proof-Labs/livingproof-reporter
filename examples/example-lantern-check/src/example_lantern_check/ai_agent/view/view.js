// SPDX-License-Identifier: Apache-2.0
(() => {
  "use strict";
  const protocol = "livingproof-view/1";
  const panel = document.getElementById("view");
  const copyPanel = document.getElementById("copy-panel");
  const chatgpt = document.getElementById("chatgpt");
  const claude = document.getElementById("claude");
  const gemini = document.getElementById("gemini");
  const grok = document.getElementById("grok");
  const providers = [chatgpt, claude, gemini, grok];
  const promptField = document.getElementById("prompt");
  const copyStatus = document.getElementById("copy-status");
  const localNote = document.getElementById("local-note");
  const unavailable = document.getElementById("launch-unavailable");
  let initialized = false;

  function setLaunch(pageUrl) {
    for (const link of providers) {
      link.removeAttribute("href");
      link.setAttribute("aria-disabled", "true");
    }
    promptField.value = "";
    copyStatus.textContent = "";
    copyPanel.hidden = true;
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
    const prompt = "Help me evaluate this robot run: " + report.href;
    promptField.value = prompt;
    for (const [link, address] of [
      [chatgpt, "https://chatgpt.com/"],
      [claude, "https://claude.ai/new"],
    ]) {
      const chat = new URL(address);
      chat.searchParams.set("q", prompt);
      link.href = chat.href;
    }
    gemini.href = "https://gemini.google.com/app";
    grok.href = "https://grok.com/";
    for (const link of providers) link.removeAttribute("aria-disabled");
    copyPanel.hidden = false;
    unavailable.hidden = true;
    localNote.hidden = !loopback;
  }

  document.getElementById("copy").addEventListener("click", async () => {
    const prompt = promptField.value;
    try {
      await navigator.clipboard.writeText(prompt);
      if (promptField.value === prompt && !copyPanel.hidden) {
        copyStatus.textContent = "Copied. Paste it into Gemini or Grok.";
      }
    } catch {
      if (promptField.value !== prompt || copyPanel.hidden) return;
      promptField.focus();
      promptField.select();
      copyStatus.textContent = "Automatic copy is unavailable. Copy the selected text.";
    }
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
