import { createMachine } from "xstate";

export const disclosureMachine = createMachine({
  initial: "closed",
  states: { closed: { on: { TOGGLE: "open" } }, open: { on: { TOGGLE: "closed" } } },
});
