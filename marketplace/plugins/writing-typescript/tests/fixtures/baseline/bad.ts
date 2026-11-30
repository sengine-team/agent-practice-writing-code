type Operation = "read" | "write";

interface RequestOptions {
  label?: string;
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

const names: string[] = [];
names[0].toUpperCase();

const options: RequestOptions = {label: undefined};
loadName();
describeOperation("write");
void options;
