import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import Composer from "./Composer.jsx";

function Harness({ onSubmit = vi.fn(), disabled = false, initial = "" }) {
  const [value, setValue] = useState(initial);
  return <Composer value={value} onChange={setValue} onSubmit={onSubmit} disabled={disabled} />;
}
const box = () => screen.getByRole("textbox", { name: /your message/i });

describe("Composer", () => {
  it("submits on Enter", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await userEvent.setup().type(box(), "hello{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("does not submit on Shift+Enter", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    await userEvent.setup().type(box(), "line one{Shift>}{Enter}{/Shift}line two");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("does not submit while an IME composition is in progress", () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} initial="আমার" />);
    fireEvent.keyDown(box(), { key: "Enter", isComposing: true });
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("ignores empty or whitespace-only text", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} initial="   " />);
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await userEvent.setup().type(box(), "{Enter}");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("submits with the Send button", async () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} initial="hi" />);
    await userEvent.setup().click(screen.getByRole("button", { name: "Send" }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("is fully disabled while the assistant is answering", () => {
    render(<Harness disabled initial="hi" />);
    expect(box()).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("shows the character counter near the limit", () => {
    render(<Harness initial={"a".repeat(1900)} />);
    expect(screen.getByText("100 characters left")).toBeInTheDocument();
  });
});