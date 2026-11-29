import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { searchEndpoints } from "@/shared/api";

const MIN_QUERY_LENGTH = 2;
const DEBOUNCE_MS = 300;

export function useGlobalSearch(enabled: boolean) {
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query), DEBOUNCE_MS);
    return () => clearTimeout(timer);
  }, [query]);

  const trimmed = debouncedQuery.trim();
  const isSearching = trimmed.length >= MIN_QUERY_LENGTH;

  const results = useQuery({
    queryKey: ["search", trimmed],
    queryFn: () => searchEndpoints.search(trimmed),
    enabled: enabled && isSearching,
  });

  return { query, setQuery, isSearching, results };
}
