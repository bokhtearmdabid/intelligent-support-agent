const LABELS = { pending: "Under review", approved: "Approved", rejected: "Not approved" };

export default function RefundPanel({ refunds }) {
  if (!refunds?.length) return null;
  const pending = refunds.filter((refund) => refund.status === "pending");

  return (
    <section className="refunds" aria-label="Refund requests">
      {pending.length > 0 && (
        <p role="status" className="refund-banner">
          Your refund request for {pending.map((refund) => refund.order_number).join(", ")} is with
          our support team. The decision will appear in this chat.
        </p>
      )}
      <ul>
        {refunds.map((refund) => (
          <li key={refund.id}>
            <span>{refund.order_number}</span>
            <span className={`chip chip-${refund.status}`}>
              {LABELS[refund.status] ?? refund.status}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}