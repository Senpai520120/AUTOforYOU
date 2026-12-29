import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
    // Playwright artifacts. The HTML report is ~500 KB of inline JS in a single
    // file: without these rules `npm run lint` gives hundreds of errors in generated
    // code and drowns out the real warnings for the source files.
    "playwright-report/**",
    "test-results/**",
    "blob-report/**",
    // Storybook build (11.15): the generated bundle.
    "storybook-static/**",
    // Stryker: copies of the code with changes, and its report.
    ".stryker-tmp/**",
    "reports/**",
  ]),
  {
    rules: {
      "react-hooks/set-state-in-effect": "warn",
      "react/no-unescaped-entities": "warn",
      "@next/next/no-html-link-for-pages": "warn",
      "@typescript-eslint/no-unused-vars": "warn",
      "react-hooks/exhaustive-deps": "warn",
    },
  },
  {
    // Playwright fixtures accept a `use(...)` callback: this is not a React hook.
    files: ["e2e/**/*.ts"],
    rules: {
      "react-hooks/rules-of-hooks": "off",
    },
  },
]);

export default eslintConfig;
