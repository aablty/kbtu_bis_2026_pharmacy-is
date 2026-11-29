import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { adminEndpoints } from "@/shared/api";
import { useSessionStore } from "@/shared/auth";
import { i18n } from "@/shared/config";
import { TooltipProvider } from "@/shared/ui/tooltip";
import { UsersPanel } from "./users-panel";

vi.mock("@/shared/api/admin-endpoints", () => ({
  adminEndpoints: {
    users: { list: vi.fn(), update: vi.fn() },
  },
}));

function renderPanel() {
  const queryClient = new QueryClient();
  return render(
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={queryClient}>
        <TooltipProvider>
          <UsersPanel />
        </TooltipProvider>
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

describe("UsersPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useSessionStore.getState().setUser({
      user_id: 1,
      email: "self@example.com",
      full_name: "Self User",
      phone: null,
      role: "admin",
      is_active: true,
      notify_email: true,
      notify_whatsapp: false,
    });
    vi.mocked(adminEndpoints.users.list).mockResolvedValue({
      total: 2,
      items: [
        {
          user_id: 1,
          email: "self@example.com",
          full_name: "Self User",
          role: "admin",
          phone: null,
          is_active: true,
          created_at: "2024-01-01T00:00:00Z",
        },
        {
          user_id: 2,
          email: "other@example.com",
          full_name: "Other User",
          role: "customer",
          phone: null,
          is_active: true,
          created_at: "2024-01-01T00:00:00Z",
        },
      ],
    });
  });

  it("disables the role select and active switch for the current session user's own row", async () => {
    renderPanel();

    const selfRow = (await screen.findByText("Self User")).closest("tr");
    const selfSelect = selfRow?.querySelector("select");
    const selfSwitch = selfRow?.querySelector("button[role='switch']");
    expect(selfSelect).toBeDisabled();
    expect(selfSwitch).toBeDisabled();
  });

  it("leaves another row's role select and active switch enabled", async () => {
    renderPanel();

    const otherRow = (await screen.findByText("Other User")).closest("tr");
    const otherSelect = otherRow?.querySelector("select");
    const otherSwitch = otherRow?.querySelector("button[role='switch']");
    expect(otherSelect).toBeEnabled();
    expect(otherSwitch).toBeEnabled();
  });
});
