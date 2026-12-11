// SPDX-License-Identifier: Apache-2.0
// stdin: {"values": [stored timestamp or null, ...], "origins": [origin line, ...]}
// stdout: the readable form, the earlier report's own script, and origin pieces.
import { originPieces, storedTimeText } from "../viewer/src/time.ts";

// The earlier report's inline time script. A failure returns "" so the page
// leaves the stored text alone.
function reference(iso) {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms) || typeof Intl === "undefined" || !Intl.DateTimeFormat) {
    return "";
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
    const parts = {};
    formatter.formatToParts(date).forEach(function (part) {
      parts[part.type] = part.value;
    });
    if (!parts.day || !parts.month || !parts.year || !parts.hour || !parts.minute) {
      return "";
    }
    let zone = "";
    try {
      const names = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" });
      const found = names.formatToParts(date).find(function (part) {
        return part.type === "timeZoneName";
      });
      if (found && found.value) {
        zone = found.value;
      }
    } catch {
      zone = "";
    }
    if (!zone) {
      const minutesEast = -date.getTimezoneOffset();
      if (minutesEast === 0) {
        zone = "UTC";
      } else {
        const sign = minutesEast >= 0 ? "+" : "-";
        const absolute = Math.abs(minutesEast);
        const hours = String(Math.floor(absolute / 60)).padStart(2, "0");
        const minutes = String(absolute % 60).padStart(2, "0");
        zone = minutes === "00" ? "UTC" + sign + hours : "UTC" + sign + hours + ":" + minutes;
      }
    }
    return parts.day + " " + parts.month + " " + parts.year + ", " + parts.hour + ":" + parts.minute + " " + zone;
  } catch {
    return "";
  }
}

let input = "";
process.stdin.on("data", (chunk) => {
  input += chunk;
});
process.stdin.on("end", () => {
  const data = JSON.parse(input);
  const values = (data.values || []).map(function (value) {
    const shown = storedTimeText(value);
    return {
      input: value,
      missing: shown === null,
      text: shown ? shown.text : null,
      datetime: shown ? shown.datetime : null,
      reference: typeof value === "string" && value !== "" ? reference(value) : "",
    };
  });
  const origins = (data.origins || []).map(function (origin) {
    return { input: origin, pieces: originPieces(origin) };
  });
  const sample = new Date("2026-12-10T08:57:33Z");
  let zone = "";
  const names = new Intl.DateTimeFormat(undefined, { timeZoneName: "short" });
  const found = names.formatToParts(sample).find(function (part) {
    return part.type === "timeZoneName";
  });
  if (found && found.value) {
    zone = found.value;
  }
  process.stdout.write(
    JSON.stringify({
      values: values,
      origins: origins,
      offsetMinutes: sample.getTimezoneOffset(),
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      zoneName: zone,
    }),
  );
});
