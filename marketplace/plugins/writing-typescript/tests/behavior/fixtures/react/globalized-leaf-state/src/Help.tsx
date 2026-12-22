import { create } from "zustand";

const useHelpStore = create<{ open: boolean; toggle: () => void }>((set) => ({
  open: false,
  toggle: () => set((state) => ({ open: !state.open })),
}));

export function HelpDisclosure() {
  const { open, toggle } = useHelpStore();
  return <section><button onClick={toggle}>Help</button>{open && <p>Contact support.</p>}</section>;
}
