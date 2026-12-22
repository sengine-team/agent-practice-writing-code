type Operation = "read" | "write";

function describeOperation(operation: Operation): string {
  switch (operation) {
    case "read":
      return "reading";
    case "write":
      return "writing";
  }
}

function loadName(): Promise<string> {
  return Promise.resolve("Ada");
}

export async function message(operation: Operation): Promise<string> {
  const name = await loadName();
  return `${name} is ${describeOperation(operation)}`;
}
