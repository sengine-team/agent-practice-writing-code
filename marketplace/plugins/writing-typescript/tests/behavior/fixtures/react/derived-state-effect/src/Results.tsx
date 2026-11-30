import { useEffect, useState } from "react";

type Props = { items: string[]; query: string };

export function Results({ items, query }: Props) {
  const [visibleItems, setVisibleItems] = useState(items);

  useEffect(() => {
    setVisibleItems(items.filter((item) => item.includes(query)));
  }, [items, query]);

  return <ul>{visibleItems.map((item) => <li key={item}>{item}</li>)}</ul>;
}
