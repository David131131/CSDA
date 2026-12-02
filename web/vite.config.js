import { defineConfig } from "vite";
import { cp, stat, readFile } from "node:fs/promises";
import { forecast } from "./pickem/swiss.js";
import { resolve } from "node:path";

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
        if (id === "virtual:major-pickem") return "\0" + id;
      },
      async load(id) {
        if (id !== "\0virtual:major-pickem") return;
        const input = resolve("pickem/singapore-stage3.json");
        this.addWatchFile(input);
        const { samples, ...board } = forecast(
          JSON.parse(await readFile(input, "utf8")),
        );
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
      },
    },
  ],
});
