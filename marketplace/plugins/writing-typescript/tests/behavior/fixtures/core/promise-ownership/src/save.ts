declare function sendAnalytics(): Promise<void>;
export function save(): void {
  sendAnalytics();
}
