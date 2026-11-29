import { apiClient } from "./client";
import type { SearchResults } from "./search-types";

export const searchEndpoints = {
  search: (q: string) =>
    apiClient
      .get<SearchResults>("/search", { params: { q } })
      .then((r) => r.data),
};
