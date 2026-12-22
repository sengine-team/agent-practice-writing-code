import { QueryClient } from "@tanstack/react-query";
import { setup } from "xstate";

export const queryClient = new QueryClient();
export const refreshMachine = setup({
  types: { events: {} as { type: "refresh" } },
}).createMachine({ initial: "idle", states: { idle: { on: { refresh: "idle" } } } });
