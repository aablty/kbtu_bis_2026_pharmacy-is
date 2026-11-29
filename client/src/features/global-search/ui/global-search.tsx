import { SearchIcon } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { useSessionStore } from "@/shared/auth";
import { useIsMobile } from "@/shared/lib/use-mobile";
import { Button } from "@/shared/ui/button";
import {
  Command,
  CommandDialog,
  CommandInput,
  CommandList,
} from "@/shared/ui/command";
import {
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
} from "@/shared/ui/input-group";
import { Popover, PopoverAnchor, PopoverContent } from "@/shared/ui/popover";
import { useGlobalSearch } from "../model/use-global-search";
import { GlobalSearchResults } from "./global-search-results";

function ResultsBody({
  isSearching,
  isLoading,
  isError,
  results,
  locale,
  onNavigate,
  t,
}: {
  isSearching: boolean;
  isLoading: boolean;
  isError: boolean;
  results: ReturnType<typeof useGlobalSearch>["results"]["data"];
  locale: string;
  onNavigate: (path: string) => void;
  t: ReturnType<typeof useTranslation>["t"];
}) {
  if (!isSearching) return null;
  if (isLoading) {
    return (
      <p className="px-3 py-6 text-center text-sm text-muted-foreground">
        {t("search.loading")}
      </p>
    );
  }
  if (isError || !results) {
    return (
      <p className="px-3 py-6 text-center text-sm text-destructive">
        {t("search.error")}
      </p>
    );
  }
  const total =
    results.medicines.length +
    results.orders.length +
    results.prescriptions.length;
  if (total === 0) {
    return (
      <p className="px-3 py-6 text-center text-sm text-muted-foreground">
        {t("search.empty")}
      </p>
    );
  }
  return (
    <GlobalSearchResults
      results={results}
      locale={locale}
      onNavigate={onNavigate}
      t={t}
    />
  );
}

export function GlobalSearch() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const isMobile = useIsMobile();
  const user = useSessionStore((state) => state.user);
  const [open, setOpen] = useState(false);
  const { query, setQuery, isSearching, results } = useGlobalSearch(!!user);

  if (!user) return null;

  function handleNavigate(path: string) {
    setOpen(false);
    setQuery("");
    navigate(path);
  }

  const body = (
    <ResultsBody
      isSearching={isSearching}
      isLoading={results.isLoading}
      isError={results.isError}
      results={results.data}
      locale={i18n.language}
      onNavigate={handleNavigate}
      t={t}
    />
  );

  if (isMobile) {
    return (
      <>
        <Button
          variant="ghost"
          size="icon"
          aria-label={t("search.openLabel")}
          onClick={() => setOpen(true)}
        >
          <SearchIcon />
        </Button>
        <CommandDialog
          open={open}
          onOpenChange={setOpen}
          title={t("search.openLabel")}
          description={t("search.placeholder")}
        >
          <Command shouldFilter={false}>
            <CommandInput
              autoFocus
              placeholder={t("search.placeholder")}
              value={query}
              onValueChange={setQuery}
            />
            <CommandList>{body}</CommandList>
          </Command>
        </CommandDialog>
      </>
    );
  }

  return (
    <Popover open={open && isSearching} onOpenChange={setOpen}>
      <PopoverAnchor asChild>
        <InputGroup className="h-9 w-56">
          <InputGroupAddon>
            <SearchIcon className="size-4 shrink-0 opacity-50" />
          </InputGroupAddon>
          <InputGroupInput
            type="search"
            aria-label={t("search.openLabel")}
            placeholder={t("search.placeholder")}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => setOpen(true)}
          />
        </InputGroup>
      </PopoverAnchor>
      <PopoverContent
        align="start"
        className="w-80 p-0"
        onOpenAutoFocus={(e) => e.preventDefault()}
      >
        <Command shouldFilter={false}>
          <CommandList>{body}</CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
