type User = { id: string };
export async function loadUser(): Promise<User> {
  return (await fetch("/api/user").then((response) => response.json())) as User;
}
