export default {
  extends: ["./stylelint.config.mjs"],
  rules: {
    "unit-disallowed-list": ["vh", "vw", "dvh", "dvw"],
    "selector-max-specificity": null,
    "selector-max-compound-selectors": null,
    "selector-max-combinators": null,
  },
};
