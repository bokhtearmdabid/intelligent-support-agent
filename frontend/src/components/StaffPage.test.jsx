import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { expire, logout } = vi.hoisted(() => ({ expire: vi.fn(), logout: vi.fn() }));

vi.mock("../useAuth.js", () => ({
  useAuth: () => ({
    user: {
      email: "staff@example.com",
      role: "support_agent",
    },
    logout,
    expire,
  }),
}));

vi.mock("../api.js", async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    api: { refundRequests: vi.fn(), refundRequest: vi.fn(), decideRefund: vi.fn() },
  };
});

import { api, ApiError } from "../api.js";
import StaffPage from "./StaffPage.jsx";

const ID = "11111111-1111-4111-8111-111111111111";

const refund = (overrides = {}) => ({
  id: ID,
  order_number: "ORD-DEMO0001",
  customer_email: "rahim@example.com",
  amount: "3390.00",
  reason: "Screen cracked on arrival",
  eligibility: {
    delivered_at: "2026-12-01T10:00:00Z",
    days_since_delivery: 3,
    payment_received: true,
    damaged_defective_or_wrong_item: { window_days: 7, window_ends: "2026-12-08", within_window: true },
    change_of_mind_unopened: { window_days: 3, window_ends: "2026-12-04", within_window: false },
  },
  status: "pending",
  created_at: "2026-12-04T09:00:00Z",
  decided_by: null,
  decided_at: null,
  note: "",
  notify_status: "waiting",
  ...overrides,
});

async function chooseAndConfirm(user, which) {
  await user.click(await screen.findByRole("radio", { name: which }));
  await user.click(screen.getByRole("button", { name: "Review decision" }));
  await user.click(await screen.findByRole("button", { name: /confirm (approval|rejection)/i }));
}

beforeEach(() => {
  vi.clearAllMocks();
  api.refundRequests.mockResolvedValue({ results: [refund()], next: null });
  api.refundRequest.mockResolvedValue(refund());
});

describe("StaffPage", () => {
  it("lists pending requests", async () => {
    render(<StaffPage requestId={null} />);
    expect(await screen.findByText("ORD-DEMO0001")).toBeInTheDocument();
    expect(screen.getByText("rahim@example.com")).toBeInTheDocument();
    expect(api.refundRequests.mock.calls[0][0]).toBe("pending");
  });

  it("shows the customer's reason as plain text, never as HTML", async () => {
    api.refundRequest.mockResolvedValue(refund({ reason: '<img src=x onerror="window.__xss = 1">' }));
    const { container } = render(<StaffPage requestId={ID} />);
    expect(await screen.findByText(/<img src=x/)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(window.__xss).toBeUndefined();
  });

  it("needs two steps to approve and sends the decision", async () => {
    api.decideRefund.mockResolvedValue(
      refund({ status: "approved", decided_by: "staff@example.com", customer_notification: "queued" }),
    );
    render(<StaffPage requestId={ID} />);
    await chooseAndConfirm(userEvent.setup(), /approve the refund/i);

    expect(await screen.findByText(/queued and will be sent shortly/i)).toBeInTheDocument();
    expect(api.decideRefund).toHaveBeenCalledWith(ID, "approve", "");
  });

  it("requires a note to reject", async () => {
    api.decideRefund.mockResolvedValue(refund({ status: "rejected", customer_notification: "sent" }));
    render(<StaffPage requestId={ID} />);
    const user = userEvent.setup();

    await user.click(await screen.findByRole("radio", { name: /reject/i }));
    const review = screen.getByRole("button", { name: "Review decision" });
    expect(review).toBeDisabled();

    await user.type(screen.getByLabelText(/note \(the customer will see this\)/i), "Item was used");
    expect(review).toBeEnabled();
    await user.click(review);
    await user.click(await screen.findByRole("button", { name: /confirm rejection/i }));

    expect(api.decideRefund).toHaveBeenCalledWith(ID, "reject", "Item was used");
  });

  it("shows a conflict message without logging the staff member out", async () => {
    api.decideRefund.mockRejectedValue(
      new ApiError(409, { detail: "This request has already been decided.", code: "already_decided" }),
    );
    render(<StaffPage requestId={ID} />);
    await chooseAndConfirm(userEvent.setup(), /approve the refund/i);

    expect(await screen.findByRole("alert")).toHaveTextContent("already been decided");
    expect(expire).not.toHaveBeenCalled();
  });

  it("treats 'not allowed' as an answer, not an expired session", async () => {
    api.decideRefund.mockRejectedValue(
      new ApiError(403, { detail: "You cannot decide your own request.", code: "not_allowed" }),
    );
    render(<StaffPage requestId={ID} />);
    await chooseAndConfirm(userEvent.setup(), /approve the refund/i);

    expect(await screen.findByRole("alert")).toHaveTextContent("cannot decide your own request");
    expect(expire).not.toHaveBeenCalled();
  });
});