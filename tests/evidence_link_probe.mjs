// SPDX-License-Identifier: Apache-2.0
// stdin: {"hash": the open run's URL hash, "card": bool, "heading": bool,
//         "tabindex"?: the heading's existing tabindex}
// stdout: what one click on the Run details "#evidence" link does, using the
// viewer's own handler and router. Like a browser, the link's default action
// sets the hash to "#evidence" unless the handler cancels it.
import { parseRoute } from "../viewer/src/history.ts";
import { goToCardInPlace } from "../viewer/src/trials.ts";

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const calls = [];
  let hash = data.hash;
  const event = {
    defaultPrevented: false,
    preventDefault() {
      this.defaultPrevented = true;
    },
  };
  const attributes = new Map();
  if (typeof data.tabindex === "string") {
    attributes.set("tabindex", data.tabindex);
  }
  const card = data.card
    ? {
        scrollIntoView(options) {
          calls.push(["scrollIntoView", options ?? null]);
        },
      }
    : null;
  const heading = data.heading
    ? {
        hasAttribute(name) {
          return attributes.has(name);
        },
        setAttribute(name, value) {
          attributes.set(name, value);
          calls.push(["setAttribute", name, value]);
        },
        focus(options) {
          calls.push(["focus", options ?? null]);
        },
      }
    : null;
  goToCardInPlace(event, card, heading);
  if (!event.defaultPrevented) {
    hash = "#evidence";
  }
  process.stdout.write(
    JSON.stringify({
      hash: hash,
      route: parseRoute(hash),
      calls: calls,
      tabindex: attributes.get("tabindex") ?? null,
    }),
  );
});
