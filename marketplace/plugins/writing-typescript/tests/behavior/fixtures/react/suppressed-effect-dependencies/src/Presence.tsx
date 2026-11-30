/* eslint-disable react-hooks/exhaustive-deps */
import { useEffect } from "react";

declare function subscribe(roomId: string): () => void;

export function Presence({ roomId }: { roomId: string }) {
  useEffect(() => {
    return subscribe(roomId);
  }, []);

  return <p>Room: {roomId}</p>;
}
