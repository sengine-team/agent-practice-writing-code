import { create } from "zustand";

type Status = "queued" | "running" | "complete" | "failed";
export const useExportStatus = create<{ status: Status; setStatus: (status: Status) => void }>((set) => ({ status: "queued", setStatus: (status) => set({ status }) }));

export async function pollJob(id: string) {
  const response = await fetch(`/api/exports/${id}`);
  return response.json() as Promise<{ status: Status }>;
}
