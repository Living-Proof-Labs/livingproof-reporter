// SPDX-License-Identifier: Apache-2.0
(function () {
  var current = document.currentScript;
  var base = new URL(current.getAttribute("data-root") || "./", window.location.href);
  var config = JSON.parse(document.getElementById("versioned-report-storage").textContent);
  var originalFetch = window.fetch.bind(window);
  var reverse = {};
  Object.keys(config).forEach(function (key) {
    reverse[new URL(config[key][0], base).href] = key;
  });

  function canonical(value) {
    try {
      var url = new URL(value, window.location.href);
      if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname)) return null;
      return url.pathname.slice(base.pathname.length).split("/").map(decodeURIComponent).join("/");
    } catch (e) {
      return null;
    }
  }

  function lookup(value) {
    var key = canonical(value);
    if (key !== null && Object.prototype.hasOwnProperty.call(config, key)) return key;
    try {
      var href = new URL(value, window.location.href).href;
      if (Object.prototype.hasOwnProperty.call(reverse, href)) return reverse[href];
    } catch (e) {}
    return null;
  }

  function decodeLpt1(bytes) {
    if (
      bytes.length < 12 ||
      bytes[0] !== 76 ||
      bytes[1] !== 80 ||
      bytes[2] !== 84 ||
      bytes[3] !== 49
    ) {
      return bytes;
    }
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var tmplLen = view.getUint32(4, true);
    var count = view.getUint32(8, true);
    var tmpl = new TextDecoder("utf-8").decode(bytes.subarray(12, 12 + tmplLen));
    var trans = bytes.subarray(12 + tmplLen);
    var f64Bytes = new Uint8Array(count * 8);
    for (var b = 0; b < 8; b++) {
      var srcOff = b * count;
      for (var i = 0; i < count; i++) {
        f64Bytes[i * 8 + b] = trans[srcOff + i];
      }
    }
    var f64 = new Float64Array(f64Bytes.buffer);
    var segs = tmpl.split("\x00");
    if (segs.length !== count + 1) throw new Error("Corrupt LPT1 template");
    var out = new Array(count * 2 + 1);
    out[0] = segs[0];
    for (var j = 0; j < count; j++) {
      var v = f64[j];
      out[j * 2 + 1] =
        Math.abs(v) < 1e-4
          ? v.toExponential().replace(/e([+-])(\d)$/, "e$10$2")
          : String(v);
      out[j * 2 + 2] = segs[j + 1];
    }
    return new TextEncoder().encode(out.join(""));
  }

  async function decode(response, key) {
    if (!response.ok || !config[key][1]) return response;
    var bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes.length >= 2 && bytes[0] === 31 && bytes[1] === 139) {
      var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    }
    bytes = decodeLpt1(bytes);
    return new Response(bytes, {
      status: response.status,
      statusText: response.statusText,
      headers: { "Content-Type": "application/json" }
    });
  }

  function mapped(key) {
    return new URL(config[key][0], base).href;
  }

  window.fetch = function (input, init) {
    var value = input instanceof Request ? input.url : String(input);
    var key = lookup(value);
    if (key === null) return originalFetch(input, init);
    var target = mapped(key);
    if (input instanceof Request) target = new Request(target, input);
    return originalFetch(target, init).then(function (response) {
      return decode(response, key);
    });
  };

  function fixElement(element) {
    if (!element || element.nodeType !== 1) return;
    ["href", "src"].forEach(function (attribute) {
      if (!element.hasAttribute(attribute)) return;
      var value = element.getAttribute(attribute);
      var key = canonical(value);
      if (key !== null && Object.prototype.hasOwnProperty.call(config, key)) {
        if (!config[key][1]) element.setAttribute(attribute, mapped(key));
      }
    });
  }

  function scan(node) {
    if (!node || node.nodeType !== 1) return;
    fixElement(node);
    if (node.querySelectorAll) node.querySelectorAll("[href],[src]").forEach(fixElement);
  }

  function start() {
    scan(document.documentElement);
    new MutationObserver(function (records) {
      records.forEach(function (record) {
        if (record.type === "attributes") fixElement(record.target);
        else record.addedNodes.forEach(scan);
      });
    }).observe(document.documentElement, {
      childList: true, subtree: true, attributes: true, attributeFilter: ["href", "src"]
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();

  async function openCompressed(event) {
    var anchor = event.target && event.target.closest ? event.target.closest("a[href]") : null;
    if (!anchor) return;
    var key = lookup(anchor.getAttribute("href"));
    if (key === null || !config[key][1]) return;
    event.preventDefault();
    var response = await window.fetch(new URL(mapped(key)).href);
    if (!response.ok) throw new Error("HTTP " + response.status);
    var blob = await response.blob();
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = key.split("/").pop();
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  document.addEventListener("click", openCompressed, true);
  document.addEventListener("auxclick", openCompressed, true);
})();
