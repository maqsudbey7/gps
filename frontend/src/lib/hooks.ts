import { useEffect, useState } from "react";

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => { const id = setTimeout(() => setV(value), ms); return () => clearTimeout(id); }, [value, ms]);
  return v;
}

/** "" -> null, aks holda kesilgan matn */
export const nullIfEmpty = (s: string | undefined) => (s && s.trim() !== "" ? s.trim() : null);
export const numOrNull = (s: string | undefined) => (s && s.trim() !== "" ? Number(s) : null);
