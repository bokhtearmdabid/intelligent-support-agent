import { useEffect, useRef } from "react";

export default function Composer({ value, onChange, onSubmit, disabled, maxLength = 2000 }) {
  const textareaRef = useRef(null);
  const canSend = !disabled && value.trim().length > 0;
  const remaining = maxLength - value.length;

  useEffect(() => {
    if (!disabled) textareaRef.current?.focus();
  }, [disabled]);

  function handleKeyDown(event) {
    // Enter = পাঠাও, Shift+Enter = নতুন লাইন, IME লেখার মাঝখানে (isComposing) পাঠানো নয়
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (canSend) onSubmit();
    }
  }

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        if (canSend) onSubmit();
      }}
    >
      <label htmlFor="message" className="sr-only">Your message</label>
      <textarea
        id="message"
        ref={textareaRef}
        rows={2}
        maxLength={maxLength}
        value={value}
        disabled={disabled}
        placeholder="Ask about your order or our policies… (বাংলায়ও লিখতে পারেন)"
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      <div className="composer-bar">
        <span className={remaining < 100 ? "counter warn" : "counter"} aria-live="polite">
          {remaining < 200 ? `${remaining} characters left` : ""}
        </span>
        <button type="submit" className="primary" disabled={!canSend}>Send</button>
      </div>
    </form>
  );
}