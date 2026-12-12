// SPDX-License-Identifier: Apache-2.0
// Build the existing viewer into a flat set of static files.
// Node runs this build only. The shipped page is the files copied to outDir.
import { cp, mkdtemp, mkdir, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const viewerRoot = dirname(fileURLToPath(import.meta.url));
const defaultOut = resolve(viewerRoot, "../src/livingproof_reporter/static");
const outDir = process.env.VIEWER_OUT_DIR ? resolve(process.env.VIEWER_OUT_DIR) : defaultOut;
const reviewGuide = "review-instructions-v1.md";
const expected = ["app.js", "dm-sans-latin.woff2", "index.html", reviewGuide, "run-files.js", "style.css"];

if (outDir === viewerRoot || outDir.startsWith(viewerRoot + "/")) {
  throw new Error("Refusing to build the viewer into its own source tree: " + outDir);
}

const staging = await mkdtemp(resolve(tmpdir(), "livingproof-viewer-"));

const shared = {
  configFile: false,
  root: viewerRoot,
  publicDir: false,
  logLevel: "warn",
  define: {
    "process.env.NODE_ENV": JSON.stringify("production"),
  },
};

try {
  await build({
    ...shared,
    build: {
      outDir: staging,
      emptyOutDir: true,
      sourcemap: false,
      minify: false,
      cssMinify: false,
      reportCompressedSize: false,
      copyPublicDir: false,
      lib: {
        entry: resolve(viewerRoot, "src/run-files.ts"),
        name: "LivingProofRun",
        formats: ["umd"],
        fileName: () => "run-files.js",
      },
      rollupOptions: {
        output: {
          exports: "named",
          banner: [
            "// SPDX-License-Identifier: Apache-2.0",
            "/* Built from viewer/src/run-files.ts. Edit that file, then run task viewer:build. */",
          ].join("\n"),
        },
      },
    },
  });

  await build({
    ...shared,
    build: {
      outDir: staging,
      emptyOutDir: false,
      sourcemap: false,
      minify: false,
      cssMinify: false,
      reportCompressedSize: false,
      copyPublicDir: false,
      rollupOptions: {
        input: resolve(viewerRoot, "src/app.ts"),
        output: {
          format: "iife",
          entryFileNames: "app.js",
          assetFileNames: "[name][extname]",
          banner: "/* Built from viewer/src/app.ts. Edit that file, then run task viewer:build. */",
        },
      },
    },
  });

  await cp(resolve(viewerRoot, "index.html"), resolve(staging, "index.html"));
  await cp(resolve(viewerRoot, "style.css"), resolve(staging, "style.css"));
  await cp(resolve(viewerRoot, reviewGuide), resolve(staging, reviewGuide));
  await cp(
    resolve(viewerRoot, "fonts/dm-sans-latin.woff2"),
    resolve(staging, "dm-sans-latin.woff2"),
  );

  const names = (await readdir(staging)).filter((name) => name !== ".gitkeep").sort();
  const wanted = [...expected].sort();
  if (names.join("\n") !== wanted.join("\n")) {
    throw new Error(
      "Viewer build produced [" + names.join(", ") + "]; expected [" + wanted.join(", ") + "]",
    );
  }

  await mkdir(outDir, { recursive: true });
  for (const name of expected) {
    await cp(resolve(staging, name), resolve(outDir, name));
  }
} finally {
  await rm(staging, { recursive: true, force: true });
}
