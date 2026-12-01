import { defineConfig } from "vite";
import { cp, stat } from "node:fs/promises";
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
