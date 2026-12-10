// SPDX-License-Identifier: Apache-2.0
// A stored descriptor icon may be painted as a CSS mask. It is not inserted
// into the document. A picture with a style rule, a script, or a reference
// that leaves this SVG is left off the mark, and the mark shows a letter.

const BLOCKED_ELEMENT =
  /<\s*(?:script|style|foreignobject|iframe|embed|object|image|use|link|animate|animatetransform|set|mpath|feimage)\b/i;

function decodeEntities(value: string): string | null {
  let decoded = "";
  for (let index = 0; index < value.length; index += 1) {
    if (value[index] !== "&") {
      decoded += value[index];
      continue;
    }
    const end = value.indexOf(";", index + 1);
    if (end === -1 || end - index > 12) {
      decoded += value[index];
      continue;
    }
    const token = value.slice(index + 1, end);
    let code: number | null = null;
    if (/^#x[0-9a-f]+$/i.test(token)) {
      code = Number.parseInt(token.slice(2), 16);
    } else if (/^#\d+$/.test(token)) {
      code = Number.parseInt(token.slice(1), 10);
    } else if (/^amp$/i.test(token)) {
      decoded += "&";
      index = end;
      continue;
    } else if (/^lt$/i.test(token)) {
      decoded += "<";
      index = end;
      continue;
    } else if (/^gt$/i.test(token)) {
      decoded += ">";
      index = end;
      continue;
    } else if (/^quot$/i.test(token)) {
      decoded += '"';
      index = end;
      continue;
    } else if (/^apos$/i.test(token)) {
      decoded += "'";
      index = end;
      continue;
    }
    if (code === null) {
      decoded += value[index];
      continue;
    }
    if (!Number.isFinite(code) || code < 0 || code > 0x10ffff) {
      return null;
    }
    try {
      decoded += String.fromCodePoint(code);
    } catch {
      return null;
    }
    index = end;
  }
  return decoded;
}

function localFragment(target: string): boolean {
  const compact = target.replace(/\s+/g, "");
  let decoded = compact;
  try {
    decoded = decodeURIComponent(compact);
  } catch {
    return false;
  }
  return decoded.startsWith("#") && !/[:/\\]/.test(decoded.slice(1));
}

function attributesStayLocal(svg: string, name: string): boolean {
  const pattern = new RegExp("(?:^|[\\s])" + name + "\\s*=\\s*", "gi");
  for (const match of svg.matchAll(pattern)) {
    const rest = svg.slice((match.index ?? 0) + match[0].length);
    const quote = rest[0];
    if (quote !== "'" && quote !== '"') {
      return false;
    }
    const end = rest.indexOf(quote, 1);
    if (end === -1 || !localFragment(rest.slice(1, end))) {
      return false;
    }
  }
  return true;
}

function referencesStayLocal(svg: string): boolean {
  let from = 0;
  const lower = svg.toLowerCase();
  while (from < svg.length) {
    const start = lower.indexOf("url(", from);
    if (start === -1) {
      break;
    }
    const open = svg.indexOf("(", start);
    const close = svg.indexOf(")", open + 1);
    if (open === -1 || close === -1) {
      return false;
    }
    let target = svg.slice(open + 1, close).trim();
    const quote = target[0];
    if ((quote === "'" || quote === '"') && target.endsWith(quote)) {
      target = target.slice(1, -1).trim();
    }
    if (!localFragment(target)) {
      return false;
    }
    from = close + 1;
  }
  return attributesStayLocal(svg, "(?:xlink:)?href") && attributesStayLocal(svg, "src");
}

export function safeMarkIcon(markup: string | null): string | null {
  if (typeof markup !== "string") {
    return null;
  }
  const svg = markup.trim();
  if (!/^<svg(\s|>)/i.test(svg) || !/<\/svg>$/i.test(svg)) {
    return null;
  }
  const decoded = decodeEntities(svg);
  if (decoded === null) {
    return null;
  }
  if (BLOCKED_ELEMENT.test(decoded) || /(?:^|[\s/"'])style\s*=/i.test(decoded)) {
    return null;
  }
  if (/\son[a-z]+\s*=/i.test(decoded) || /javascript:/i.test(decoded)) {
    return null;
  }
  if (!referencesStayLocal(decoded)) {
    return null;
  }
  return svg;
}
