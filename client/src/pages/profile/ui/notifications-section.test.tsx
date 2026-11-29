import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it } from "vitest";
import { useSessionStore } from "@/shared/auth";
import { i18n } from "@/shared/config";
import { NotificationsSection } from "./notifications-section";

function renderSection() {
  const queryClient = new QueryClient();
  return render(
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={queryClient}>
        <NotificationsSection />
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

function setUser(phone: string | null) {
  useSessionStore.getState().setUser({
    user_id: 1,
    email: "a@example.com",
    full_name: "A Test",
    phone,
    role: "customer",
    is_active: true,
    notify_email: true,
    notify_whatsapp: false,
  });
}

describe("NotificationsSection", () => {
  beforeEach(() => {
    useSessionStore.getState().clearSession();
  });

  it("disables the WhatsApp toggle when the user has no phone", () => {
    setUser(null);
    renderSection();
    expect(screen.getByLabelText("WhatsApp notifications")).toBeDisabled();
  });

  it("enables the WhatsApp toggle when the user has a phone", () => {
    setUser("+77011234567");
    renderSection();
    expect(screen.getByLabelText("WhatsApp notifications")).toBeEnabled();
  });
});
