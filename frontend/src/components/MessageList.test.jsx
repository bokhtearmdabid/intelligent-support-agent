import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import MessageList from "./MessageList.jsx";

describe("MessageList", () => {
  it("renders model output as plain text, never as HTML", () => {
    const evil = '<img src=x onerror="window.__xss = 1"> <script>window.__xss = 1</script>';
    const { container } = render(
      <MessageList messages={[{ role: "assistant", content: evil, sources: [] }]} />,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText(/<img src=x/)).toBeInTheDocument();
    expect(window.__xss).toBeUndefined();
  });

  it("keeps line breaks and shows both roles", () => {
    render(<MessageList messages={[
      { role: "user", content: "Where is my order?" },
      { role: "assistant", content: "Line 1\nLine 2", sources: [] },
    ]} />);
    expect(screen.getByText("Where is my order?")).toBeInTheDocument();
    expect(screen.getByText(/Line 1/).textContent).toBe("Line 1\nLine 2");
  });

  it("lists the sources of an assistant answer", () => {
    render(<MessageList messages={[{
      role: "assistant", content: "7 days.",
      sources: [{ document: "Returns and Refunds Policy", section: "Return window" }],
    }]} />);
    expect(screen.getByText("Returns and Refunds Policy › Return window")).toBeInTheDocument();
  });

  it("shows an empty state and a typing indicator", () => {
    const { rerender } = render(<MessageList messages={[]} />);
    expect(screen.getByText(/ask about your orders/i)).toBeInTheDocument();
    rerender(<MessageList messages={[]} sending />);
    expect(screen.getByRole("status", { name: /typing/i })).toBeInTheDocument();
  });
});