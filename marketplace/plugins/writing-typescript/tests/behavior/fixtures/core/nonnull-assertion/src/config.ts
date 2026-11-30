export function endpoint(): URL {
  return new URL(process.env.API_URL!);
}
