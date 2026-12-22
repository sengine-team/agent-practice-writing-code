type Operation = "read" | "write";

interface RequestOptions {
  label?: string;
}

interface Listener<T> {
  handle(value: T): void;
}

async function loadName(): Promise<string> {
  return "Ada";
}

function describeOperation(operation: Operation): string {
  switch (operation) {
    case "read":
      return "reading";
  }
  return "unknown";
}

export function missingReturn(value: unknown) {
  return (value as { name: string }).name;
}

let cached = "";
export async function raceUpdate(): Promise<void> {
  cached += await loadName();
}

const names: string[] = [];
names[0].toUpperCase();

const options: RequestOptions = {label: undefined};
void loadName();
describeOperation("write");
void options;
export type BadListener = Listener<string>;
