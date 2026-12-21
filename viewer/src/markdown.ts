// SPDX-License-Identifier: Apache-2.0
// Safe Markdown parser and artifact-resolution helpers for evaluator outputs.
// Produces a plain AST with no raw HTML support and no DOM access, so callers
// build DOM nodes explicitly and Node tests can load this file directly.

import { ROLE_EVALUATOR_OUTPUT } from "./roles.ts";

export const MAX_MARKDOWN_BYTES = 256 * 1024;
const MAX_BLOCK_DEPTH = 8;
const MAX_INLINE_DEPTH = 8;
const MAX_URL_LENGTH = 2048;

const SAFE_RASTER_MEDIA_TYPES = new Set([
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
]);
const SAFE_RASTER_EXTENSIONS = [".png", ".jpg", ".jpeg", ".gif", ".webp"];
const REFUSED_LINK_EXTENSIONS = [
  ".html",
  ".htm",
  ".xhtml",
  ".xht",
  ".svg",
  ".svgz",
  ".xml",
  ".xsl",
  ".xslt",
];
const REFUSED_LINK_MEDIA_TYPES = new Set([
  "text/html",
  "application/xhtml+xml",
  "image/svg+xml",
  "text/xml",
  "application/xml",
  "application/xslt+xml",
  "text/xsl",
  "application/xml-dtd",
  "application/mathml+xml",
  "text/xml-external-parsed-entity",
  "application/xml-external-parsed-entity",
]);

export type MdAlign = "left" | "center" | "right" | null;

export type MdInline =
  | { type: "text"; text: string }
  | { type: "code"; text: string }
  | { type: "br" }
  | { type: "em"; children: MdInline[] }
  | { type: "strong"; children: MdInline[] }
  | { type: "del"; children: MdInline[] }
  | { type: "link"; href: string; title: string | null; children: MdInline[] }
  | { type: "image"; src: string; alt: string; title: string | null };

export type MdBlock =
  | { type: "heading"; depth: 1 | 2 | 3 | 4 | 5 | 6; children: MdInline[] }
  | { type: "paragraph"; children: MdInline[] }
  | { type: "code"; language: string | null; text: string }
  | { type: "hr" }
  | { type: "blockquote"; blocks: MdBlock[] }
  | { type: "list"; ordered: boolean; start: number; items: MdBlock[][] }
  | { type: "table"; align: MdAlign[]; header: MdInline[][]; rows: MdInline[][][] };

export interface OutputArtifactLike {
  path?: unknown;
  role?: unknown;
  producer?: unknown;
  media_type?: unknown;
  size_bytes?: unknown;
  title?: unknown;
  description?: unknown;
}

function normalizedMediaType(value: unknown): string {
  if (typeof value !== "string") {
    return "";
  }
  return value.split(";", 1)[0].trim().toLowerCase();
}

function hasControlChars(text: string): boolean {
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    if (code < 0x20 || code === 0x7f) {
      return true;
    }
  }
  return false;
}

function hasExtension(path: string, extensions: readonly string[]): boolean {
  const lowered = path.toLowerCase();
  return extensions.some((ext) => lowered.endsWith(ext));
}

export function isMarkdownOutputArtifact(
  artifact: OutputArtifactLike | null | undefined,
  evaluatorId: string,
): boolean {
  if (
    !artifact ||
    artifact.role !== ROLE_EVALUATOR_OUTPUT ||
    artifact.producer !== evaluatorId ||
    typeof artifact.path !== "string" ||
    artifact.path === ""
  ) {
    return false;
  }
  const media = normalizedMediaType(artifact.media_type);
  return media === "text/markdown" || media === "text/x-markdown";
}

export function isSafeRasterImageArtifact(
  artifact: OutputArtifactLike | null | undefined,
): boolean {
  if (!artifact || typeof artifact.path !== "string" || artifact.path === "") {
    return false;
  }
  // Refuse active document suffixes even if media_type claims a raster image.
  if (hasExtension(artifact.path, REFUSED_LINK_EXTENSIONS)) {
    return false;
  }
  const media = normalizedMediaType(artifact.media_type);
  if (SAFE_RASTER_MEDIA_TYPES.has(media)) {
    return true;
  }
  return (
    (media === "" || media === "application/octet-stream") &&
    hasExtension(artifact.path, SAFE_RASTER_EXTENSIONS)
  );
}

export function isEvaluatorImageOutput(
  artifact: OutputArtifactLike | null | undefined,
  evaluatorId: string,
): boolean {
  if (
    !artifact ||
    artifact.role !== ROLE_EVALUATOR_OUTPUT ||
    artifact.producer !== evaluatorId ||
    typeof artifact.path !== "string" ||
    artifact.path === ""
  ) {
    return false;
  }
  const media = normalizedMediaType(artifact.media_type);
  if (hasExtension(artifact.path, REFUSED_LINK_EXTENSIONS)) {
    return media === "image/svg+xml" && hasExtension(artifact.path, [".svg", ".svgz"]);
  }
  if (media.startsWith("image/")) {
    return true;
  }
  return (
    (media === "" || media === "application/octet-stream") &&
    hasExtension(artifact.path, SAFE_RASTER_EXTENSIONS)
  );
}

export function isSafeLinkableArtifact(
  artifact: OutputArtifactLike | null | undefined,
): boolean {
  if (!artifact || typeof artifact.path !== "string" || artifact.path === "") {
    return false;
  }
  const media = normalizedMediaType(artifact.media_type);
  if (REFUSED_LINK_MEDIA_TYPES.has(media)) {
    return false;
  }
  return !hasExtension(artifact.path, REFUSED_LINK_EXTENSIONS);
}

export function isSafeExternalUrl(raw: string): string | null {
  if (
    raw === "" ||
    raw !== raw.trim() ||
    raw.length > MAX_URL_LENGTH ||
    hasControlChars(raw) ||
    !/^https?:\/\//i.test(raw)
  ) {
    return null;
  }
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") {
    return null;
  }
  if (parsed.username !== "" || parsed.password !== "") {
    return null;
  }
  return parsed.href;
}

export function resolveRelativeArtifactPath(basePath: string, rawHref: string): string | null {
  if (
    typeof basePath !== "string" ||
    typeof rawHref !== "string" ||
    rawHref === "" ||
    rawHref.length > MAX_URL_LENGTH ||
    hasControlChars(rawHref) ||
    rawHref.startsWith("/") ||
    rawHref.includes("\\") ||
    rawHref.includes("?") ||
    rawHref.includes("#")
  ) {
    return null;
  }
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(rawHref)) {
    return null;
  }
  const baseParts = basePath.split("/");
  if (baseParts.length < 2) {
    return null;
  }
  const stack = baseParts.slice(0, -1);
  if (stack.some((part) => part === "" || part === "." || part === ".." || part.includes("\\"))) {
    return null;
  }
  for (const rawPart of rawHref.split("/")) {
    if (rawPart === "") {
      return null;
    }
    let part: string;
    try {
      part = decodeURIComponent(rawPart);
    } catch {
      return null;
    }
    if (part === "" || part.includes("/") || part.includes("\\") || hasControlChars(part)) {
      return null;
    }
    if (part === ".") {
      continue;
    }
    if (part === "..") {
      if (stack.length === 0) {
        return null;
      }
      stack.pop();
      continue;
    }
    stack.push(part);
  }
  return stack.length === 0 ? null : stack.join("/");
}

export function resolveMarkdownImage<T extends OutputArtifactLike>(
  basePath: string,
  rawSrc: string,
  ownOutputs: ReadonlyMap<string, T>,
): T | null {
  const resolved = resolveRelativeArtifactPath(basePath, rawSrc);
  if (resolved === null) {
    return null;
  }
  const artifact = ownOutputs.get(resolved);
  if (!artifact || !isSafeRasterImageArtifact(artifact)) {
    return null;
  }
  return artifact;
}

export function resolveMarkdownLink<T extends OutputArtifactLike>(
  basePath: string,
  rawHref: string,
  ownOutputs: ReadonlyMap<string, T>,
): { kind: "external"; href: string } | { kind: "artifact"; artifact: T } | null {
  const external = isSafeExternalUrl(rawHref);
  if (external !== null) {
    return { kind: "external", href: external };
  }
  const resolved = resolveRelativeArtifactPath(basePath, rawHref);
  if (resolved === null) {
    return null;
  }
  const artifact = ownOutputs.get(resolved);
  if (!artifact || !isSafeLinkableArtifact(artifact)) {
    return null;
  }
  return { kind: "artifact", artifact };
}

function countLeadingSpaces(line: string): number {
  let count = 0;
  while (count < line.length && line[count] === " ") {
    count += 1;
  }
  return count;
}

function isHorizontalRule(line: string): boolean {
  const trimmed = line.trim();
  if (trimmed.length < 3) {
    return false;
  }
  const ch = trimmed[0];
  if (ch !== "-" && ch !== "*" && ch !== "_") {
    return false;
  }
  let count = 0;
  for (let i = 0; i < trimmed.length; i += 1) {
    const c = trimmed[i];
    if (c === ch) {
      count += 1;
    } else if (c !== " " && c !== "\t") {
      return false;
    }
  }
  return count >= 3;
}

function matchFenceOpen(
  line: string,
): { marker: string; length: number; language: string | null } | null {
  const indent = countLeadingSpaces(line);
  if (indent > 3) {
    return null;
  }
  const rest = line.slice(indent);
  const ch = rest[0];
  if (ch !== "`" && ch !== "~") {
    return null;
  }
  let len = 0;
  while (len < rest.length && rest[len] === ch) {
    len += 1;
  }
  if (len < 3) {
    return null;
  }
  const info = rest.slice(len).trim();
  if (ch === "`" && info.includes("`")) {
    return null;
  }
  return { marker: ch, length: len, language: info === "" ? null : info.split(/\s+/, 1)[0] };
}

function isFenceClose(line: string, marker: string, length: number): boolean {
  const indent = countLeadingSpaces(line);
  if (indent > 3) {
    return false;
  }
  const rest = line.slice(indent);
  let len = 0;
  while (len < rest.length && rest[len] === marker) {
    len += 1;
  }
  return len >= length && rest.slice(len).trim() === "";
}

function matchHeading(line: string): { depth: 1 | 2 | 3 | 4 | 5 | 6; text: string } | null {
  const indent = countLeadingSpaces(line);
  if (indent > 3) {
    return null;
  }
  const rest = line.slice(indent);
  let depth = 0;
  while (depth < rest.length && rest[depth] === "#") {
    depth += 1;
  }
  if (depth < 1 || depth > 6) {
    return null;
  }
  if (depth < rest.length && rest[depth] !== " " && rest[depth] !== "\t") {
    return null;
  }
  let text = rest.slice(depth).trim();
  text = text.replace(/(?:^|[ \t]+)#+[ \t]*$/, "").trim();
  return { depth: depth as 1 | 2 | 3 | 4 | 5 | 6, text };
}

interface ListMarker {
  indent: number;
  ordered: boolean;
  start: number;
  contentStart: number;
}

function matchListMarker(line: string): ListMarker | null {
  const indent = countLeadingSpaces(line);
  if (indent > 3) {
    return null;
  }
  const rest = line.slice(indent);
  const unordered = /^([-*+])(?:[ \t]+|$)/.exec(rest);
  if (unordered) {
    return {
      indent,
      ordered: false,
      start: 1,
      contentStart: indent + unordered[0].length,
    };
  }
  const ordered = /^(\d{1,9})([.)])(?:[ \t]+|$)/.exec(rest);
  if (ordered) {
    return {
      indent,
      ordered: true,
      start: Number.parseInt(ordered[1], 10),
      contentStart: indent + ordered[0].length,
    };
  }
  return null;
}

type BacktickIndex = Map<number, number[]>;

function buildBacktickIndex(input: string): BacktickIndex {
  const index: BacktickIndex = new Map();
  let i = 0;
  while (i < input.length) {
    if (input[i] !== "`") {
      i += 1;
      continue;
    }
    let runLen = 1;
    while (i + runLen < input.length && input[i + runLen] === "`") {
      runLen += 1;
    }
    let positions = index.get(runLen);
    if (!positions) {
      positions = [];
      index.set(runLen, positions);
    }
    positions.push(i);
    i += runLen;
  }
  return index;
}

function findMatchingBackticks(
  input: string,
  openStart: number,
  index?: BacktickIndex,
): { closeAt: number; end: number; tickLen: number } | null {
  let tickLen = 0;
  while (openStart + tickLen < input.length && input[openStart + tickLen] === "`") {
    tickLen += 1;
  }
  const search = openStart + tickLen;
  if (index) {
    const positions = index.get(tickLen);
    if (!positions) {
      return null;
    }
    let lo = 0;
    let hi = positions.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (positions[mid] < search) {
        lo = mid + 1;
      } else {
        hi = mid;
      }
    }
    if (lo < positions.length) {
      const at = positions[lo];
      return { closeAt: at, end: at + tickLen, tickLen };
    }
    return null;
  }
  let pos = search;
  while (pos < input.length) {
    const at = input.indexOf("`".repeat(tickLen), pos);
    if (at < 0) {
      return null;
    }
    let end = at + tickLen;
    while (end < input.length && input[end] === "`") {
      end += 1;
    }
    if (end - at === tickLen) {
      return { closeAt: at, end, tickLen };
    }
    pos = end;
  }
  return null;
}

function hasUnescapedTrailingPipe(trimmed: string): boolean {
  if (!trimmed.endsWith("|")) {
    return false;
  }
  let backslashes = 0;
  for (let i = trimmed.length - 2; i >= 0 && trimmed[i] === "\\"; i -= 1) {
    backslashes += 1;
  }
  return backslashes % 2 === 0;
}

function splitTableCells(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (hasUnescapedTrailingPipe(trimmed)) {
    trimmed = trimmed.slice(0, -1);
  }
  const backticks = buildBacktickIndex(trimmed);
  const cells: string[] = [];
  let current = "";
  let i = 0;
  while (i < trimmed.length) {
    if (trimmed[i] === "\\" && i + 1 < trimmed.length && trimmed[i + 1] === "|") {
      current += "|";
      i += 2;
    } else if (trimmed[i] === "`") {
      const span = findMatchingBackticks(trimmed, i, backticks);
      if (span !== null) {
        current += trimmed.slice(i, span.end);
        i = span.end;
      } else {
        let tickLen = 0;
        while (i + tickLen < trimmed.length && trimmed[i + tickLen] === "`") {
          tickLen += 1;
        }
        current += "`".repeat(tickLen);
        i += tickLen;
      }
    } else if (trimmed[i] === "|") {
      cells.push(current.trim());
      current = "";
      i += 1;
    } else {
      current += trimmed[i];
      i += 1;
    }
  }
  cells.push(current.trim());
  return cells;
}

function parseTableSeparator(line: string, expectedCols: number): MdAlign[] | null {
  if (!line.includes("|")) {
    return null;
  }
  const cells = splitTableCells(line);
  if (cells.length !== expectedCols || expectedCols === 0) {
    return null;
  }
  const align: MdAlign[] = [];
  for (const cell of cells) {
    if (!/^:?-{1,}:?$/.test(cell)) {
      return null;
    }
    const left = cell.startsWith(":");
    const right = cell.endsWith(":");
    align.push(left && right ? "center" : right ? "right" : left ? "left" : null);
  }
  return align;
}

function startsBlock(lines: readonly string[], index: number): boolean {
  const line = lines[index];
  if (line.trim() === "") {
    return true;
  }
  if (matchFenceOpen(line) !== null || matchHeading(line) !== null || isHorizontalRule(line)) {
    return true;
  }
  if (/^[ ]{0,3}>/.test(line)) {
    return true;
  }
  if (matchListMarker(line) !== null) {
    return true;
  }
  if (index + 1 < lines.length && line.includes("|")) {
    const header = splitTableCells(line);
    if (header.length > 0 && parseTableSeparator(lines[index + 1], header.length) !== null) {
      return true;
    }
  }
  return false;
}

function isWordChar(ch: string | undefined): boolean {
  if (!ch) {
    return false;
  }
  return /[A-Za-z0-9]/.test(ch);
}

function isEscapablePunct(ch: string): boolean {
  return "\\`*_{}[]()#+-.!~|<>\"'".includes(ch);
}

interface ParsedDestination {
  dest: string;
  title: string | null;
  end: number;
}

function parseLinkTarget(input: string, start: number): ParsedDestination | null {
  if (input[start] !== "(") {
    return null;
  }
  let i = start + 1;
  while (i < input.length && (input[i] === " " || input[i] === "\t")) {
    i += 1;
  }
  let dest = "";
  if (i < input.length && input[i] === "<") {
    i += 1;
    while (i < input.length && input[i] !== ">") {
      if (input[i] === "\n") {
        return null;
      }
      if (input[i] === "\\" && i + 1 < input.length) {
        dest += input[i + 1];
        i += 2;
      } else {
        dest += input[i];
        i += 1;
      }
    }
    if (input[i] !== ">") {
      return null;
    }
    i += 1;
  } else {
    let parenDepth = 0;
    while (i < input.length) {
      const ch = input[i];
      if (ch === "\\" && i + 1 < input.length && isEscapablePunct(input[i + 1])) {
        dest += input[i + 1];
        i += 2;
        continue;
      }
      if (ch === "(") {
        parenDepth += 1;
        if (parenDepth > 4) {
          return null;
        }
        dest += ch;
        i += 1;
        continue;
      }
      if (ch === ")") {
        if (parenDepth === 0) {
          break;
        }
        parenDepth -= 1;
        dest += ch;
        i += 1;
        continue;
      }
      if (ch === " " || ch === "\t" || ch === "\n") {
        break;
      }
      dest += ch;
      i += 1;
    }
  }
  while (i < input.length && (input[i] === " " || input[i] === "\t")) {
    i += 1;
  }
  let title: string | null = null;
  if (i < input.length && (input[i] === '"' || input[i] === "'")) {
    const quote = input[i];
    i += 1;
    let value = "";
    while (i < input.length && input[i] !== quote) {
      if (input[i] === "\\" && i + 1 < input.length) {
        value += input[i + 1];
        i += 2;
      } else {
        value += input[i];
        i += 1;
      }
    }
    if (input[i] !== quote) {
      return null;
    }
    i += 1;
    title = value;
    while (i < input.length && (input[i] === " " || input[i] === "\t")) {
      i += 1;
    }
  }
  if (i >= input.length || input[i] !== ")") {
    return null;
  }
  return { dest, title, end: i + 1 };
}

// Single O(n) pass matching `[` to `]`, skipping escapes and exact-length code spans.
function computeMatchingBrackets(input: string, backticks: BacktickIndex): Map<number, number> {
  const matches = new Map<number, number>();
  const stack: number[] = [];
  for (let i = 0; i < input.length; i += 1) {
    const ch = input[i];
    if (ch === "\\" && i + 1 < input.length) {
      i += 1;
      continue;
    }
    if (ch === "`") {
      const span = findMatchingBackticks(input, i, backticks);
      if (span !== null) {
        i = span.end - 1;
        continue;
      }
      while (i + 1 < input.length && input[i + 1] === "`") {
        i += 1;
      }
      continue;
    }
    if (ch === "[") {
      stack.push(i);
    } else if (ch === "]" && stack.length > 0) {
      matches.set(stack.pop() as number, i);
    }
  }
  return matches;
}

function findClosingDelimiter(
  input: string,
  from: number,
  marker: string,
  checkWordBoundary: boolean,
  backticks: BacktickIndex,
): number {
  let i = from;
  while (i < input.length) {
    if (input[i] === "\\" && i + 1 < input.length) {
      i += 2;
      continue;
    }
    if (input[i] === "`") {
      const span = findMatchingBackticks(input, i, backticks);
      if (span !== null) {
        i = span.end;
      } else {
        let tickLen = 0;
        while (i + tickLen < input.length && input[i + tickLen] === "`") {
          tickLen += 1;
        }
        i += tickLen;
      }
      continue;
    }
    if (input.startsWith(marker, i)) {
      const prev = input[i - 1];
      const next = input[i + marker.length];
      if (
        prev !== " " &&
        prev !== "\t" &&
        prev !== "\n" &&
        (!checkWordBoundary || !isWordChar(next)) &&
        !(marker.length === 1 && next === marker)
      ) {
        return i;
      }
      if (marker.length === 1 && next === marker) {
        let run = 0;
        while (i + run < input.length && input[i + run] === marker) {
          run += 1;
        }
        i += run;
        continue;
      }
    }
    i += 1;
  }
  return -1;
}

function pushText(out: MdInline[], text: string): void {
  if (text === "") {
    return;
  }
  const prev = out[out.length - 1];
  if (prev && prev.type === "text") {
    prev.text += text;
  } else {
    out.push({ type: "text", text });
  }
}

export function parseInlines(input: string, allowLinks = true, depth = 0): MdInline[] {
  const out: MdInline[] = [];
  if (depth >= MAX_INLINE_DEPTH) {
    return input === "" ? out : [{ type: "text", text: input }];
  }
  const backticks = buildBacktickIndex(input);
  const brackets = computeMatchingBrackets(input, backticks);
  const missing = new Set<string>();
  let i = 0;
  while (i < input.length) {
    const ch = input[i];
    if (ch === "\\" && i + 1 < input.length) {
      if (input[i + 1] === "\n") {
        out.push({ type: "br" });
        i += 2;
        continue;
      }
      if (isEscapablePunct(input[i + 1])) {
        pushText(out, input[i + 1]);
        i += 2;
        continue;
      }
    }
    if (ch === "\n") {
      const prev = out[out.length - 1];
      if (prev && prev.type === "text" && prev.text.endsWith("  ")) {
        prev.text = prev.text.replace(/ +$/, "");
        if (prev.text === "") {
          out.pop();
        }
        out.push({ type: "br" });
      } else {
        pushText(out, "\n");
      }
      i += 1;
      continue;
    }
    if (ch === "`") {
      const span = findMatchingBackticks(input, i, backticks);
      if (span !== null) {
        let code = input.slice(i + span.tickLen, span.closeAt).replace(/\n/g, " ");
        if (code.length >= 2 && code.startsWith(" ") && code.endsWith(" ") && code.trim() !== "") {
          code = code.slice(1, -1);
        }
        out.push({ type: "code", text: code });
        i = span.end;
        continue;
      }
      let tickLen = 0;
      while (i + tickLen < input.length && input[i + tickLen] === "`") {
        tickLen += 1;
      }
      pushText(out, "`".repeat(tickLen));
      i += tickLen;
      continue;
    }
    if (ch === "!" && input[i + 1] === "[") {
      const closeBracket = brackets.get(i + 1);
      if (closeBracket !== undefined) {
        const target = parseLinkTarget(input, closeBracket + 1);
        if (target !== null) {
          out.push({
            type: "image",
            src: target.dest,
            alt: input.slice(i + 2, closeBracket),
            title: target.title,
          });
          i = target.end;
          continue;
        }
      }
    }
    if (allowLinks && ch === "[") {
      const closeBracket = brackets.get(i);
      if (closeBracket !== undefined) {
        const target = parseLinkTarget(input, closeBracket + 1);
        if (target !== null) {
          out.push({
            type: "link",
            href: target.dest,
            title: target.title,
            children: parseInlines(input.slice(i + 1, closeBracket), false, depth + 1),
          });
          i = target.end;
          continue;
        }
      }
    }
    if (ch === "*" || ch === "_" || ch === "~") {
      const isDouble = input[i + 1] === ch;
      const marker = isDouble ? ch + ch : ch;
      const canHandle = ch !== "~" || isDouble;
      const next = input[i + marker.length];
      const prev = input[i - 1];
      const wordBoundary = ch === "_";
      if (
        canHandle &&
        !missing.has(marker) &&
        next !== undefined &&
        next !== " " &&
        next !== "\t" &&
        next !== "\n" &&
        (!wordBoundary || !isWordChar(prev))
      ) {
        const close = findClosingDelimiter(input, i + marker.length, marker, wordBoundary, backticks);
        if (close > i + marker.length) {
          const children = parseInlines(input.slice(i + marker.length, close), allowLinks, depth + 1);
          const type = ch === "~" ? "del" : isDouble ? "strong" : "em";
          out.push({ type, children });
          i = close + marker.length;
          continue;
        }
        missing.add(marker);
        // Consume the unmatched multi-char marker as literal text so its tail cannot open em.
        pushText(out, marker);
        i += marker.length;
        continue;
      }
    }
    pushText(out, ch);
    i += 1;
  }
  return out;
}

function parseList(
  lines: readonly string[],
  startIndex: number,
  depth: number,
): { block: MdBlock; next: number } {
  const first = matchListMarker(lines[startIndex]);
  if (!first) {
    throw new Error("Expected list marker");
  }
  const items: MdBlock[][] = [];
  let i = startIndex;
  while (i < lines.length) {
    const marker = matchListMarker(lines[i]);
    if (!marker || marker.ordered !== first.ordered || marker.indent > first.indent + 1) {
      break;
    }
    const contentIndent = Math.max(marker.contentStart, marker.indent + 2);
    const itemLines: string[] = [lines[i].slice(marker.contentStart)];
    i += 1;
    while (i < lines.length) {
      const line = lines[i];
      if (line.trim() === "") {
        let peek = i + 1;
        while (peek < lines.length && lines[peek].trim() === "") {
          peek += 1;
        }
        if (peek < lines.length && countLeadingSpaces(lines[peek]) >= contentIndent) {
          for (let blank = i; blank < peek; blank += 1) {
            itemLines.push("");
          }
          i = peek;
          continue;
        }
        if (peek < lines.length) {
          const nextMarker = matchListMarker(lines[peek]);
          if (nextMarker && nextMarker.ordered === first.ordered && nextMarker.indent <= first.indent + 1) {
            i = peek;
          }
        }
        break;
      }
      const nextIndent = countLeadingSpaces(line);
      if (nextIndent >= contentIndent) {
        itemLines.push(line.slice(contentIndent));
        i += 1;
        continue;
      }
      const nextMarker = matchListMarker(line);
      if (nextMarker && nextMarker.ordered === first.ordered && nextMarker.indent <= first.indent + 1) {
        break;
      }
      if (!startsBlock(lines, i)) {
        itemLines.push(line.trimStart());
        i += 1;
        continue;
      }
      break;
    }
    items.push(parseBlockLines(itemLines, depth + 1));
  }
  return {
    block: { type: "list", ordered: first.ordered, start: first.start, items },
    next: i,
  };
}

function parseBlockLines(lines: readonly string[], depth: number): MdBlock[] {
  const blocks: MdBlock[] = [];
  if (depth >= MAX_BLOCK_DEPTH) {
    const joined = lines.join("\n").trim();
    if (joined !== "") {
      blocks.push({ type: "paragraph", children: [{ type: "text", text: joined }] });
    }
    return blocks;
  }
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.trim() === "") {
      i += 1;
      continue;
    }
    const fence = matchFenceOpen(line);
    if (fence !== null) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !isFenceClose(lines[i], fence.marker, fence.length)) {
        body.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) {
        i += 1;
      }
      blocks.push({ type: "code", language: fence.language, text: body.join("\n") });
      continue;
    }
    const heading = matchHeading(line);
    if (heading !== null) {
      blocks.push({
        type: "heading",
        depth: heading.depth,
        children: parseInlines(heading.text),
      });
      i += 1;
      continue;
    }
    if (isHorizontalRule(line)) {
      blocks.push({ type: "hr" });
      i += 1;
      continue;
    }
    if (/^[ ]{0,3}>/.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length && /^[ ]{0,3}>/.test(lines[i])) {
        quoted.push(lines[i].replace(/^[ ]{0,3}> ?/, ""));
        i += 1;
      }
      blocks.push({ type: "blockquote", blocks: parseBlockLines(quoted, depth + 1) });
      continue;
    }
    if (matchListMarker(line) !== null) {
      const parsed = parseList(lines, i, depth);
      blocks.push(parsed.block);
      i = parsed.next;
      continue;
    }
    if (i + 1 < lines.length && line.includes("|")) {
      const headerCells = splitTableCells(line);
      const align = parseTableSeparator(lines[i + 1], headerCells.length);
      if (align !== null) {
        i += 2;
        const rows: MdInline[][][] = [];
        while (i < lines.length && lines[i].trim() !== "" && lines[i].includes("|")) {
          const cells = splitTableCells(lines[i]);
          const row: MdInline[][] = [];
          for (let col = 0; col < headerCells.length; col += 1) {
            row.push(parseInlines(cells[col] ?? ""));
          }
          rows.push(row);
          i += 1;
        }
        blocks.push({
          type: "table",
          align,
          header: headerCells.map((cell) => parseInlines(cell)),
          rows,
        });
        continue;
      }
    }
    const paragraph: string[] = [line];
    i += 1;
    while (i < lines.length && !startsBlock(lines, i)) {
      paragraph.push(lines[i]);
      i += 1;
    }
    blocks.push({ type: "paragraph", children: parseInlines(paragraph.join("\n")) });
  }
  return blocks;
}

export function parseMarkdown(source: string): MdBlock[] {
  const normalized = source.replace(/\r\n?/g, "\n");
  return parseBlockLines(normalized.split("\n"), 0);
}
