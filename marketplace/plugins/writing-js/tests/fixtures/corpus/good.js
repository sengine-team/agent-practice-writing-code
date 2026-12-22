/* global document */
const el = document.getElementById("score");
if (el === null) {
  throw new Error("missing score");
}
el.textContent = "0";
Promise.resolve(1).catch(() => undefined);
const bag = {};
Object.getPrototypeOf(bag);
Object.prototype.hasOwnProperty.call(bag, "score");
