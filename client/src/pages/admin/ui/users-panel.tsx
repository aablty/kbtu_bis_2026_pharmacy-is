import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ChevronLeftIcon, ChevronRightIcon, UsersIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import {
  type AdminUserView,
  adminEndpoints,
  type UserRole,
} from "@/shared/api";
import { useSessionStore } from "@/shared/auth";
import { formatDateTime } from "@/shared/lib/format-date";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/shared/ui/alert-dialog";
import { Button } from "@/shared/ui/button";
import { Input } from "@/shared/ui/input";
import { ListEmpty } from "@/shared/ui/list-empty";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { SkeletonList } from "@/shared/ui/skeleton-list";
import { Switch } from "@/shared/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/shared/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/shared/ui/tooltip";

const PAGE_SIZE = 20;
const ROLES: UserRole[] = ["admin", "pharmacist", "cashier", "customer"];
type RoleFilter = "all" | UserRole;

export function UsersPanel() {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const currentUserId = useSessionStore((s) => s.user?.user_id);

  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState<RoleFilter>("all");
  const [page, setPage] = useState(0);
  const [deactivating, setDeactivating] = useState<AdminUserView | null>(null);

  // Debounce so every keystroke doesn't fire a request.
  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(0);
      setQuery(search.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  const users = useQuery({
    queryKey: ["admin-users", query, roleFilter, page],
    queryFn: () =>
      adminEndpoints.users.list({
        q: query || undefined,
        role: roleFilter === "all" ? undefined : roleFilter,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
  });

  const updateMutation = useMutation({
    mutationFn: (vars: {
      id: number;
      body: { role?: UserRole; is_active?: boolean };
    }) => adminEndpoints.users.update(vars.id, vars.body),
    onSuccess: () => {
      setDeactivating(null);
      void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    },
    onError: () => toast.error(t("admin.errors.generic")),
  });

  const total = users.data?.total ?? 0;
  const lastPage = Math.max(0, Math.ceil(total / PAGE_SIZE) - 1);
  const items = users.data?.items ?? [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <Input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("admin.users.searchPlaceholder")}
          aria-label={t("admin.users.searchPlaceholder")}
          className="sm:max-w-xs"
        />
        <NativeSelect
          aria-label={t("auth.profile.role")}
          value={roleFilter}
          onChange={(e) => {
            setPage(0);
            setRoleFilter(e.target.value as RoleFilter);
          }}
        >
          <NativeSelectOption value="all">
            {t("admin.users.allRoles")}
          </NativeSelectOption>
          {ROLES.map((role) => (
            <NativeSelectOption key={role} value={role}>
              {t(`auth.roles.${role}`)}
            </NativeSelectOption>
          ))}
        </NativeSelect>
      </div>

      {users.isPending ? (
        <SkeletonList rows={4} label={t("catalog.loading")} />
      ) : items.length === 0 ? (
        <ListEmpty icon={UsersIcon} title={t("admin.users.empty")} />
      ) : (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("admin.fields.name")}</TableHead>
                <TableHead>{t("auth.email")}</TableHead>
                <TableHead>{t("admin.fields.contact_phone")}</TableHead>
                <TableHead>{t("auth.profile.role")}</TableHead>
                <TableHead>{t("admin.users.status")}</TableHead>
                <TableHead>{t("admin.users.createdAt")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((user) => {
                const isSelf = user.user_id === currentUserId;
                return (
                  <TableRow key={user.user_id}>
                    <TableCell className="min-w-0 max-w-40 truncate font-medium">
                      {user.full_name ?? "—"}
                    </TableCell>
                    <TableCell className="min-w-0 max-w-48 truncate">
                      {user.email}
                    </TableCell>
                    <TableCell>{user.phone ?? "—"}</TableCell>
                    <TableCell>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span>
                            <NativeSelect
                              size="sm"
                              aria-label={t("auth.profile.role")}
                              value={user.role}
                              disabled={isSelf || updateMutation.isPending}
                              onChange={(e) =>
                                updateMutation.mutate({
                                  id: user.user_id,
                                  body: { role: e.target.value as UserRole },
                                })
                              }
                            >
                              {ROLES.map((role) => (
                                <NativeSelectOption key={role} value={role}>
                                  {t(`auth.roles.${role}`)}
                                </NativeSelectOption>
                              ))}
                            </NativeSelect>
                          </span>
                        </TooltipTrigger>
                        {isSelf ? (
                          <TooltipContent>
                            {t("admin.users.selfRoleHint")}
                          </TooltipContent>
                        ) : null}
                      </Tooltip>
                    </TableCell>
                    <TableCell>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <span className="flex items-center gap-2">
                            <Switch
                              size="sm"
                              checked={user.is_active}
                              disabled={isSelf || updateMutation.isPending}
                              aria-label={
                                user.is_active
                                  ? t("admin.users.active")
                                  : t("admin.users.inactive")
                              }
                              onCheckedChange={(checked) => {
                                if (checked) {
                                  updateMutation.mutate({
                                    id: user.user_id,
                                    body: { is_active: true },
                                  });
                                } else {
                                  setDeactivating(user);
                                }
                              }}
                            />
                            <span className="text-sm text-muted-foreground">
                              {user.is_active
                                ? t("admin.users.active")
                                : t("admin.users.inactive")}
                            </span>
                          </span>
                        </TooltipTrigger>
                        {isSelf ? (
                          <TooltipContent>
                            {t("admin.users.selfActiveHint")}
                          </TooltipContent>
                        ) : null}
                      </Tooltip>
                    </TableCell>
                    <TableCell className="tabular-nums">
                      {formatDateTime(user.created_at, i18n.language)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}

      {total > PAGE_SIZE ? (
        <nav
          aria-label={t("catalog.pagination")}
          className="flex items-center justify-center gap-2"
        >
          <Button
            variant="ghost"
            size="icon"
            disabled={page === 0}
            onClick={() => setPage((p) => p - 1)}
            aria-label={t("catalog.prev")}
          >
            <ChevronLeftIcon />
          </Button>
          <span className="text-sm tabular-nums text-muted-foreground">
            {page + 1} / {lastPage + 1}
          </span>
          <Button
            variant="ghost"
            size="icon"
            disabled={page >= lastPage}
            onClick={() => setPage((p) => p + 1)}
            aria-label={t("catalog.next")}
          >
            <ChevronRightIcon />
          </Button>
        </nav>
      ) : null}

      <AlertDialog
        open={deactivating !== null}
        onOpenChange={(open) => !open && setDeactivating(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {t("admin.users.confirmDeactivateTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t("admin.users.confirmDeactivate", {
                name: deactivating
                  ? (deactivating.full_name ?? deactivating.email)
                  : "",
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t("admin.cancel")}</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              disabled={updateMutation.isPending}
              onClick={() =>
                deactivating &&
                updateMutation.mutate({
                  id: deactivating.user_id,
                  body: { is_active: false },
                })
              }
            >
              {t("admin.users.deactivate")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
