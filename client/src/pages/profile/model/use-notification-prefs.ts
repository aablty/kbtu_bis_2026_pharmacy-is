import { useMutation } from "@tanstack/react-query";
import { userEndpoints } from "@/shared/api";
import { useSessionStore } from "@/shared/auth";

export function useUpdateNotificationPrefs() {
  return useMutation({
    mutationFn: userEndpoints.updateNotificationPrefs,
    onSuccess: (updated) => useSessionStore.getState().setUser(updated),
  });
}
