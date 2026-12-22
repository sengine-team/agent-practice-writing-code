export default {
  extends: ["./stylelint.config.mjs"],
  rules: {
    "property-disallowed-list": ["position"],
    "unit-disallowed-list": ["vh", "vw", "dvh", "dvw"],
    "declaration-property-unit-allowed-list": {
      "font-size": ["em", "%"],
    },
    "selector-max-id": 0,
    "selector-max-specificity": null,
    "selector-max-compound-selectors": null,
    "selector-max-combinators": null,
  },
};
