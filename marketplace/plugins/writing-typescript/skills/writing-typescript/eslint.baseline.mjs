import tseslint from "typescript-eslint";

const typescriptFiles = ["**/*.{ts,tsx,mts,cts}"];
const tsxFiles = ["**/*.tsx"];
const testFiles = ["**/*.{test,spec}.{ts,tsx,mts,cts}"];

async function loadOptionalPlugin(specifier) {
  try {
    const mod = await import(specifier);
    return mod.default ?? mod;
  } catch (error) {
    if (
      error &&
      typeof error === "object" &&
      "code" in error &&
      (error.code === "ERR_MODULE_NOT_FOUND" ||
        error.code === "MODULE_NOT_FOUND")
    ) {
      return null;
    }
    throw error;
  }
}

const typedConfigs = [
  ...tseslint.configs.strictTypeChecked,
  ...tseslint.configs.stylisticTypeChecked,
].map((config) => ({ ...config, files: typescriptFiles }));

const optionalConfigs = [];

const reactHooks = await loadOptionalPlugin("eslint-plugin-react-hooks");
if (reactHooks) {
  optionalConfigs.push({
    files: typescriptFiles,
    plugins: { "react-hooks": reactHooks },
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "error",
    },
  });
}

const jsxA11y = await loadOptionalPlugin("eslint-plugin-jsx-a11y");
if (jsxA11y?.flatConfigs?.recommended) {
  optionalConfigs.push({
    ...jsxA11y.flatConfigs.recommended,
    files: tsxFiles,
  });
} else if (jsxA11y?.configs?.recommended?.rules) {
  optionalConfigs.push({
    files: tsxFiles,
    plugins: { "jsx-a11y": jsxA11y },
    rules: jsxA11y.configs.recommended.rules,
  });
}

const vitest = await loadOptionalPlugin("@vitest/eslint-plugin");
if (vitest?.configs?.recommended?.rules) {
  optionalConfigs.push({
    files: testFiles,
    plugins: { vitest },
    rules: vitest.configs.recommended.rules,
  });
}

export default tseslint.config(
  ...typedConfigs,
  {
    files: typescriptFiles,
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      "@typescript-eslint/explicit-module-boundary-types": "error",
      "@typescript-eslint/method-signature-style": ["error", "property"],
      "@typescript-eslint/no-floating-promises": [
        "error",
        { ignoreVoid: false },
      ],
      "@typescript-eslint/no-misused-promises": "error",
      "@typescript-eslint/no-unnecessary-type-assertion": "error",
      "@typescript-eslint/no-unsafe-argument": "error",
      "@typescript-eslint/no-unsafe-type-assertion": "error",
      "@typescript-eslint/switch-exhaustiveness-check": "error",
      "require-atomic-updates": "error",
    },
  },
  ...optionalConfigs,
);
