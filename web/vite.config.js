import { defineConfig } from "vite";
import { cp, stat, readFile } from "node:fs/promises";
import { forecast } from "./pickem/swiss.js";
import { resolve } from "node:path";
import { publishPages } from "./publish-pages.js";

// Keep exports at their contract paths, including files added after the app was built.
export default defineConfig({
  base: "./",
  // Actions supplies the canonical owner/name after a GitHub repository rename.
  define: {
    __GITHUB_REPOSITORY__: JSON.stringify(
      process.env.GITHUB_REPOSITORY || "David131131/CSDA",
    ),
  },
  plugins: [
    {
      name: "major-pickem-snapshot",
      resolveId(id) {
        if (["virtual:major-pickem", "virtual:major-pickem-matrix"].includes(id)) return "\0" + id;
      },
      async load(id) {
        if (!["\0virtual:major-pickem", "\0virtual:major-pickem-matrix"].includes(id)) return;
        const input = resolve("pickem/stage.json");
        this.addWatchFile(input);
        const stage = JSON.parse(await readFile(input, "utf8"));
        const matrixView = id.endsWith("-matrix");
        if (matrixView && stage.matrix?.mode !== "replay") return "export default null";
        const { samples, ...board } = forecast(stage, 50000, {
          useMatrix: Boolean(stage.matrix && (matrixView || stage.matrix.mode === "frozen")),
        });
        // Serialize the scoring samples compactly in the lazy-loaded Pick’Em view.
        return (
          "export default " +
          JSON.stringify({
            ...board,
            samples: Buffer.from(samples).toString("base64"),
          })
        );
      },
    },
    {
      name: "copy-site-feeds",
      async writeBundle({ dir }) {
        for (const name of ["data", "mock", "content"]) {
          try {
            await stat(name);
          } catch (error) {
            if (error.code === "ENOENT" && name !== "mock") continue;
            throw error;
          }
          await cp(name, resolve(dir, name), { recursive: true });
        }
        await publishPages(dir);
      },
    },
  ],
});
