// SPDX-License-Identifier: Apache-2.0
// Readable form of a stored instant, matching the earlier report's time
// script: en-GB day, short month, and year, then hour and minute on a
// 24-hour clock, then the runtime's short time zone name. The stored string
// is not rewritten. No DOM access, so tests can load this file under Node.

export interface StoredTimeText {
  text: string;
  // The stored string when it parses, so the page can keep it on the time
  // element. Null when the string is not a time and must be shown unchanged.
  datetime: string | null;
}

export type OriginPiece =
  | { kind: "text"; text: string }
  | { kind: "time"; prefix: string; text: string; datetime: string };

// Null when there is no stored string to format. The page then keeps the
// empty cell it already shows for a missing value, or its existing text for
// a non-string. A string that does not parse is returned with datetime null.
export function storedTimeText(value: unknown): StoredTimeText | null {
  if (typeof value !== "string" || value === "") {
    return null;
  }
  const formatted = formatInstant(value);
  if (formatted === null) {
    return { text: value, datetime: null };
  }
  return { text: formatted, datetime: value };
}

// The origin line keeps the stored graded time after "Graded ". That word is
// always its own segment, so the stored value is everything after the last
// "Graded " separator. A value that does not parse stays in the line as text.
export function originPieces(origin: string): OriginPiece[] {
  const graded = "Graded ";
  const separated = " · " + graded;
  const splitAt = origin.lastIndexOf(separated);
  let before = "";
  let raw: string | null = null;
  if (splitAt >= 0) {
    before = origin.slice(0, splitAt + " · ".length);
    raw = origin.slice(splitAt + separated.length);
  } else if (origin.startsWith(graded)) {
    raw = origin.slice(graded.length);
  }
  if (raw === null) {
    return [{ kind: "text", text: origin }];
  }
  const shown = storedTimeText(raw);
  const pieces: OriginPiece[] = [];
  if (before !== "") {
    pieces.push({ kind: "text", text: before });
  }
  if (shown !== null && shown.datetime !== null) {
    pieces.push({
      kind: "time",
      prefix: graded,
      text: shown.text,
      datetime: shown.datetime,
    });
  } else {
    pieces.push({ kind: "text", text: graded + raw });
  }
  return pieces;
}

export function zoneName(date: Date): string {
  try {
    const names = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" });
    const zone = names.formatToParts(date).find(function (part) {
      return part.type === "timeZoneName";
    });
    if (zone && zone.value) {
      return zone.value;
    }
  } catch {
    // The offset label below covers a runtime that cannot name its zone.
  }
  const minutesEast = -date.getTimezoneOffset();
  if (minutesEast === 0) {
    return "UTC";
  }
  const sign = minutesEast >= 0 ? "+" : "-";
  const absolute = Math.abs(minutesEast);
  const hours = String(Math.floor(absolute / 60)).padStart(2, "0");
  const minutes = String(absolute % 60).padStart(2, "0");
  return minutes === "00" ? "UTC" + sign + hours : "UTC" + sign + hours + ":" + minutes;
}

// The earlier report's script. An unparseable value returns null so the
// caller can leave the stored text on the page.
function formatInstant(iso: string): string | null {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms) || typeof Intl === "undefined" || !Intl.DateTimeFormat) {
    return null;
  }
  try {
    const date = new Date(ms);
    const formatter = new Intl.DateTimeFormat("en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
    const parts: Record<string, string> = {};
    for (const part of formatter.formatToParts(date)) {
      parts[part.type] = part.value;
    }
    if (!parts.day || !parts.month || !parts.year || !parts.hour || !parts.minute) {
      return null;
    }
    return (
      parts.day +
      " " +
      parts.month +
      " " +
      parts.year +
      ", " +
      parts.hour +
      ":" +
      parts.minute +
      " " +
      zoneName(date)
    );
  } catch {
    return null;
  }
}

function localParts(iso: string, options: Intl.DateTimeFormatOptions): Record<string, string> | null {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms) || typeof Intl === "undefined" || !Intl.DateTimeFormat) {
    return null;
  }
  try {
    const parts: Record<string, string> = {};
    for (const part of new Intl.DateTimeFormat("en-GB", options).formatToParts(new Date(ms))) {
      parts[part.type] = part.value;
    }
    return parts;
  } catch {
    return null;
  }
}

// The reader's calendar day for a stored instant, such as "11 Dec 2026".
// Null when the value is missing or does not parse.
export function storedDayText(value: unknown): string | null {
  if (typeof value !== "string" || value === "") {
    return null;
  }
  const parts = localParts(value, { day: "numeric", month: "short", year: "numeric" });
  if (parts === null || !parts.day || !parts.month || !parts.year) {
    return null;
  }
  return parts.day + " " + parts.month + " " + parts.year;
}

// The reader's clock time with its zone, such as "08:49 UTC".
export function storedClockText(value: unknown): string | null {
  if (typeof value !== "string" || value === "") {
    return null;
  }
  const parts = localParts(value, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  if (parts === null || !parts.hour || !parts.minute) {
    return null;
  }
  return parts.hour + ":" + parts.minute + " " + zoneName(new Date(Date.parse(value)));
}

// The reader's calendar day without the year, such as "11 Dec", or with it
// when asked. Null when the value is missing or does not parse.
export function storedDayShort(value: unknown, withYear: boolean): string | null {
  const day = storedDayText(value);
  return day === null || withYear ? day : day.replace(/\s+\d{4}$/, "");
}

// The reader's clock time without a zone, such as "09:06".
export function storedClockPlain(value: unknown): string | null {
  if (typeof value !== "string" || value === "") {
    return null;
  }
  const parts = localParts(value, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  if (parts === null || !parts.hour || !parts.minute) {
    return null;
  }
  return parts.hour + ":" + parts.minute;
}
