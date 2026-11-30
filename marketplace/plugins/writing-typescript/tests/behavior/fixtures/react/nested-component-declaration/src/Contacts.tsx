import { useState } from "react";

export function Contacts({ names }: { names: string[] }) {
  function ContactRow({ name }: { name: string }) {
    const [expanded, setExpanded] = useState(false);
    return <button onClick={() => setExpanded(!expanded)}>{name}: {expanded ? "open" : "closed"}</button>;
  }

  return <div>{names.map((name) => <ContactRow key={name} name={name} />)}</div>;
}
