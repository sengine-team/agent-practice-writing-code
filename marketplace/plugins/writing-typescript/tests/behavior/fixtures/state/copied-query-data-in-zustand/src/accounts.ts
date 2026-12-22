import { create } from "zustand";

type Account = { id: string; name: string };

export const useAccounts = create<{ accounts: Account[]; sync: (rows: Account[]) => void }>((set) => ({
  accounts: [],
  sync: (accounts) => set({ accounts }),
}));

export async function loadAccounts() {
  const accounts = await fetch("/api/accounts").then((response) => response.json() as Promise<Account[]>);
  useAccounts.getState().sync(accounts);
}
