import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it } from "vitest";
import { useSessionStore } from "@/shared/auth";
import { i18n } from "@/shared/config";
import { GlobalSearch } from "./global-search";

function renderSearch() {
  const queryClient = new QueryClient();
  return render(
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <GlobalSearch />
        </MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );
}

describe("GlobalSearch", () => {
  beforeEach(() => {
    useSessionStore.getState().clearSession();
  });

  it("renders nothing for a logged-out user", () => {
    const { container } = renderSearch();
    expect(container).toBeEmptyDOMElement();
  });

  it("renders the search input for a signed-in user", () => {
    useSessionStore.getState().setUser({
      user_id: 1,
      email: "a@example.com",
      full_name: "A Test",
      phone: null,
      role: "customer",
      is_active: true,
      notify_email: true,
      notify_whatsapp: false,
    });

    renderSearch();

    expect(
      screen.getByPlaceholderText("Search medicines, orders, prescriptions…"),
    ).toBeInTheDocument();
  });
});
