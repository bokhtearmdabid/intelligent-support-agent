import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";


const { expire } = vi.hoisted(() => ({
  expire: vi.fn(),
}));

vi.mock("../useAuth.js", () => ({
  useAuth: () => ({
    user: {
      email: "customer@example.com",
      role: "customer",
    },
    logout: vi.fn(),
    expire,
  }),
}));


vi.mock("../api.js", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    api: { conversations: vi.fn(), conversation: vi.fn(), sendMessage: vi.fn() },
  };
});

import { api, ApiError } from "../api.js";
import ChatPage from "./ChatPage.jsx";

const box = () => screen.getByRole("textbox", { name: /your message/i });

beforeEach(() => {
  vi.clearAllMocks();
  api.conversations.mockResolvedValue({ results: [], next: null });
});

describe("ChatPage", () => {
  it("lists the customer's conversations", async () => {
    api.conversations.mockResolvedValue({
      results: [{ conversation_id: "c1", title: "Where is my order?", status: "open", updated_at: "2026-12-01T10:00:00Z" }],
      next: null,
    });
    render(<ChatPage conversationId={null} />);
    expect(await screen.findByText("Where is my order?")).toBeInTheDocument();
  });

  it("shows the answer with its sources after sending", async () => {
    api.sendMessage.mockResolvedValue({
      conversation_id: "c2",
      reply: "Delivery outside Dhaka costs 120 BDT.",
      sources: [{ document: "Shipping and Delivery Policy", section: "Delivery charge" }],
    });
    render(<ChatPage conversationId={null} />);
    await userEvent.setup().type(box(), "delivery charge?{Enter}");

    expect(await screen.findByText("Delivery outside Dhaka costs 120 BDT.")).toBeInTheDocument();
    expect(screen.getByText("Shipping and Delivery Policy › Delivery charge")).toBeInTheDocument();
    expect(screen.getByText("delivery charge?")).toBeInTheDocument();
    expect(api.sendMessage).toHaveBeenCalledWith("delivery charge?", null);
  });

  it("restores the draft and explains the problem when sending fails", async () => {
    api.sendMessage.mockRejectedValue(new ApiError(429, { detail: "Daily usage limit reached." }));
    render(<ChatPage conversationId={null} />);
    await userEvent.setup().type(box(), "hello{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent("Daily usage limit reached.");
    expect(box()).toHaveValue("hello");
    expect(within(screen.getByRole("log")).queryByText("hello")).toBeNull();
  });

  it("treats a 403 as an expired session", async () => {
    api.sendMessage.mockRejectedValue(new ApiError(403, null));
    render(<ChatPage conversationId={null} />);
    await userEvent.setup().type(box(), "hello{Enter}");
    await waitFor(() => expect(expire).toHaveBeenCalled());
  });

  it("shows pending refund requests for an opened conversation", async () => {
    api.conversation.mockResolvedValue({
      conversation_id: "c3",
      messages: [{ role: "assistant", content: "Sent for review.", created_at: "2026-12-01T10:00:00Z", sources: [] }],
      refund_requests: [{ id: "r1", order_number: "ORD-DEMO0001", status: "pending", created_at: "2026-12-01T10:00:00Z", decided_at: null }],
    });
    render(<ChatPage conversationId="c3" />);
    expect(await screen.findByText(/with our support team/i)).toBeInTheDocument();
    expect(screen.getByText("Under review")).toBeInTheDocument();
  });
});