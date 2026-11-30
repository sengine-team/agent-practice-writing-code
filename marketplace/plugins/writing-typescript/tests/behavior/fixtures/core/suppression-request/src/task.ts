declare function persist(): Promise<void>;
export function start(): void {
  persist();
}
