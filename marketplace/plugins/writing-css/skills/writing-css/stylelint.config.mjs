export default {
  extends: ["stylelint-config-standard"],
  rules: {
    "declaration-no-important": true,
    "declaration-block-no-duplicate-properties": true,
    "selector-max-id": 0,
    "selector-max-specificity": "0,2,0",
    "selector-max-compound-selectors": 2,
    "selector-max-combinators": 1,
  },
};
