import { useState } from "react";

export function Search() {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  return <form><input value={query} onChange={(event) => setQuery(event.target.value)} /><button onClick={() => setPage(page + 1)}>Page {page}</button></form>;
}
