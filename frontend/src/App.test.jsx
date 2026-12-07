
import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({ value: null }));

vi.mock("./useAuth.js", () => ({
  useAuth: () => auth.value,
}));
vi.mock("./auth.jsx", () => ({
  AuthProvider: ({ children }) => children,
}));

vi.mock("./components/ChatPage.jsx", () => ({
  default: () => "CHAT PAGE",
}));

vi.mock("./components/StaffPage.jsx", () => ({
  default: () => "STAFF PAGE",
}));

import App from "./App.jsx";

const signedIn = (role) => ({
  status: "authenticated",
  user: { email: "a@test.com", role },
  login: vi.fn(),
  register: vi.fn(),
});

beforeEach(() => {
  auth.value = null;
  window.location.hash = "";
});

describe("App routing", () => {
  it("sends a customer away from the staff area", async () => {
    auth.value = signedIn("customer");
    window.location.hash = "#/staff";

    render(<App />);

    await waitFor(() => {
      expect(window.location.hash).toBe("#/chat");
    });

    expect(screen.getByText("CHAT PAGE")).toBeInTheDocument();
  });

  it("lets support staff open the staff area", () => {
    auth.value = signedIn("support_agent");
    window.location.hash = "#/staff";

    render(<App />);

    expect(screen.getByText("STAFF PAGE")).toBeInTheDocument();
    expect(window.location.hash).toBe("#/staff");
  });

  it("shows the login form to anonymous visitors", () => {
    auth.value = {
      status: "anonymous",
      user: null,
      login: vi.fn(),
      register: vi.fn(),
    };

    render(<App />);

    expect(
      screen.getByRole("heading", { name: "Log in" })
    ).toBeInTheDocument();
  });

  it("shows a loading state while the session is being checked", () => {
    auth.value = {
      status: "loading",
      user: null,
    };

    render(<App />);

    expect(screen.getByRole("status")).toHaveTextContent("Loading");
  });
});
