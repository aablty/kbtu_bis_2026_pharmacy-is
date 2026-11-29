import type { TFunction } from "i18next";
import { FileTextIcon, PackageIcon, PillIcon } from "lucide-react";
import type { SearchResults } from "@/shared/api";
import { formatPrice } from "@/shared/lib/format-price";
import { CommandGroup, CommandItem } from "@/shared/ui/command";

export function GlobalSearchResults({
  results,
  locale,
  onNavigate,
  t,
}: {
  results: SearchResults;
  locale: string;
  onNavigate: (path: string) => void;
  t: TFunction;
}) {
  return (
    <>
      {results.medicines.length > 0 ? (
        <CommandGroup heading={t("search.medicines")}>
          {results.medicines.map((medicine) => (
            <CommandItem
              key={`medicine-${medicine.medicine_id}`}
              value={`medicine-${medicine.medicine_id}`}
              onSelect={() => onNavigate(`/catalog/${medicine.medicine_id}`)}
            >
              <PillIcon className="size-4 shrink-0 text-muted-foreground" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate">{medicine.name}</span>
                {medicine.manufacturer ? (
                  <span className="truncate text-xs text-muted-foreground">
                    {medicine.manufacturer}
                  </span>
                ) : null}
              </span>
              <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                {formatPrice(medicine.price, locale)}
              </span>
            </CommandItem>
          ))}
        </CommandGroup>
      ) : null}

      {results.orders.length > 0 ? (
        <CommandGroup heading={t("search.orders")}>
          {results.orders.map((order) => (
            <CommandItem
              key={`order-${order.order_id}`}
              value={`order-${order.order_id}`}
              onSelect={() => onNavigate(`/orders/${order.order_id}`)}
            >
              <PackageIcon className="size-4 shrink-0 text-muted-foreground" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate">
                  {t("orders.number", { id: order.order_id })}
                </span>
                <span className="truncate text-xs text-muted-foreground">
                  {t(`order.status.${order.status}`, order.status)}
                </span>
              </span>
            </CommandItem>
          ))}
        </CommandGroup>
      ) : null}

      {results.prescriptions.length > 0 ? (
        <CommandGroup heading={t("search.prescriptions")}>
          {results.prescriptions.map((prescription) => (
            <CommandItem
              key={`prescription-${prescription.prescription_id}`}
              value={`prescription-${prescription.prescription_id}`}
              onSelect={() => onNavigate("/prescriptions")}
            >
              <FileTextIcon className="size-4 shrink-0 text-muted-foreground" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate">
                  {t("search.prescriptionLabel", {
                    id: prescription.prescription_id,
                  })}
                </span>
                <span className="truncate text-xs text-muted-foreground">
                  {t(
                    `prescriptions.status.${prescription.status}`,
                    prescription.status,
                  )}
                </span>
              </span>
            </CommandItem>
          ))}
        </CommandGroup>
      ) : null}
    </>
  );
}
