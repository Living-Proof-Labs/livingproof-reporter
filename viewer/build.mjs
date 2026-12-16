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
const expected = ["app.js", "dm-sans-latin.woff2", "index.html", "run-files.js", "style.css"];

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

const bannerLines = [
  "// SPDX-License-Identifier: Apache-2.0",
  "/* Built from viewer/src/run-files.ts. Edit that file, then run task viewer:build. */",
].join("\n");

try {
  const { readFile, writeFile } = await import("node:fs/promises");
  const bootEntry = resolve(staging, "run-files-entry.ts");
  await writeFile(
    bootEntry,
    [
      `export * from ${JSON.stringify(resolve(viewerRoot, "src/run-files.ts"))};`,
      `import { startBoot } from ${JSON.stringify(resolve(viewerRoot, "src/boot.ts"))};`,
      "void startBoot();",
      "",
    ].join("\n"),
    "utf8",
  );

  await build({
    ...shared,
    build: {
      outDir: staging,
      emptyOutDir: false,
      sourcemap: false,
      minify: true,
      cssMinify: false,
      reportCompressedSize: false,
      copyPublicDir: false,
      lib: {
        entry: bootEntry,
        name: "LivingProofRun",
        formats: ["umd"],
        fileName: () => "run-files.js",
      },
      rollupOptions: {
        output: {
          exports: "named",
        },
      },
    },
  });
  await rm(bootEntry, { force: true });
  const runFilesBuilt = resolve(staging, "run-files.js");
  await writeFile(runFilesBuilt, bannerLines + "\n" + (await readFile(runFilesBuilt, "utf8")), "utf8");

  await build({
    ...shared,
    build: {
      outDir: staging,
      emptyOutDir: false,
      sourcemap: false,
      minify: true,
      cssMinify: true,
      reportCompressedSize: false,
      copyPublicDir: false,
      rollupOptions: {
        input: resolve(viewerRoot, "src/app.ts"),
        output: {
          format: "iife",
          entryFileNames: "app.js",
          assetFileNames: "[name][extname]",
        },
      },
    },
  });
  const appBuilt = resolve(staging, "app.js");
  await writeFile(
    appBuilt,
    "/* Built from viewer/src/app.ts. Edit that file, then run task viewer:build. */\n" +
      (await readFile(appBuilt, "utf8")),
    "utf8",
  );

  await cp(resolve(viewerRoot, "index.html"), resolve(staging, "index.html"));
  const rawCss = await readFile(resolve(viewerRoot, "style.css"), "utf8");
  const cssStage = resolve(staging, "_css");
  const cssIn = resolve(cssStage, "style.css");
  await mkdir(cssStage, { recursive: true });
  await writeFile(cssIn, rawCss.replace("/*", "/*!"), "utf8");
  await build({
    configFile: false,
    root: cssStage,
    publicDir: false,
    logLevel: "warn",
    build: {
      outDir: resolve(cssStage, "out"),
      emptyOutDir: true,
      sourcemap: false,
      cssMinify: true,
      reportCompressedSize: false,
      copyPublicDir: false,
      rollupOptions: {
        input: cssIn,
        output: {
          assetFileNames: "[name][extname]",
        },
      },
    },
  });
  await cp(resolve(cssStage, "out", "style.css"), resolve(staging, "style.css"));
  await rm(cssStage, { recursive: true, force: true });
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
