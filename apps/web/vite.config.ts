import path from "node:path";
import * as dotenv from "dotenv";
import { reactRouter } from "@react-router/dev/vite";
import { defineConfig } from "vite";
import tsconfigPaths from "vite-tsconfig-paths";

dotenv.config({ path: path.resolve(__dirname, ".env") });

// Expose only vars starting with VITE_
const viteEnv = Object.keys(process.env)
  .filter((k) => k.startsWith("VITE_"))
  .reduce<Record<string, string>>((a, k) => {
    a[k] = process.env[k] ?? "";
    return a;
  }, {});

export default defineConfig(() => ({
  define: {
    "process.env": JSON.stringify(viteEnv),
  },
  build: {
    assetsInlineLimit: 0,
  },
  plugins: [reactRouter(), tsconfigPaths({ projects: [path.resolve(__dirname, "tsconfig.json")] })],
  resolve: {
    alias: {
      // Next.js compatibility shims used within web
      "next/link": path.resolve(__dirname, "app/compat/next/link.tsx"),
      "next/navigation": path.resolve(__dirname, "app/compat/next/navigation.ts"),
      "next/script": path.resolve(__dirname, "app/compat/next/script.tsx"),
    },
    dedupe: ["react", "react-dom"],
  },
  server: {
    host: "127.0.0.1",
    // Pre-transform the entry points so the first page load does not wait on a request waterfall
    warmup: {
      clientFiles: [
        "./app/root.tsx",
        "./app/entry.client.tsx",
        "./app/(all)/[workspaceSlug]/layout.tsx",
        "./app/(all)/[workspaceSlug]/(projects)/layout.tsx",
        "./app/(all)/[workspaceSlug]/(projects)/projects/(detail)/[projectId]/layout.tsx",
        "./app/(all)/[workspaceSlug]/(projects)/browse/[workItem]/page.tsx",
      ],
    },
  },
  optimizeDeps: {
    // Deps that Vite otherwise discovers late and then reloads the page for
    include: ["lodash-es", "swr", "mobx", "mobx-react", "react-hook-form", "date-fns", "uuid"],
  },
  // No SSR-specific overrides needed; alias resolves to ESM build
}));
