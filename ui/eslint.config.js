import js from "@eslint/js";
import hooks from "eslint-plugin-react-hooks";
import { defineConfig } from "eslint/config";
import ts from "typescript-eslint";

export default defineConfig(
  { ignores: ["dist", "test-results", "playwright-report"] },
  js.configs.recommended,
  ts.configs.strict,
  { files: ["src/**/*.tsx"], extends: [hooks.configs.flat.recommended] },
);
