// SPDX-License-Identifier: Apache-2.0
// Plain-text hints for binary files on printable pages: what the file is and
// how to read it, for a reader that cannot open it in the page. Keyed by file
// extension, with the stored media type as a fallback. Nothing here is
// specific to an evaluator; add a type only when a hint clearly helps.
export const FORMAT_HINTS = [
  {
    extensions: ["mcap"],
    mediaTypes: ["application/x-mcap", "application/mcap"],
    hint: "MCAP robot recording, readable with the mcap Python package",
  },
  {
    extensions: ["mp4", "m4v"],
    mediaTypes: ["video/mp4"],
    hint: "MP4 video, plays in a web browser or any video player",
  },
  {
    extensions: ["webm"],
    mediaTypes: ["video/webm"],
    hint: "WebM video, plays in a web browser or any video player",
  },
];
