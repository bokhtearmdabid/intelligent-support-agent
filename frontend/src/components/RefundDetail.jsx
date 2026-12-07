import { useState } from "react";
import { api, describeError, isAuthError } from "../api.js";
import { useAuth } from "../useAuth.js";

const NOTE_MAX = 300;
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const when = (value) => (value ? dateFormat.format(new Date(value)) : "—");

const NOTICE = {
  sent: "The customer has been notified.",
  queued: "The customer notification is queued and will be sent shortly.",
  skipped: "The customer notification was already handled.",
  failed: "The decision is saved, but sending the customer notification failed. It will be retried.",
};

function Row({ label, children }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  );
}

function Window({ label, info }) {
  if (!info) return null;
  return (
    <Row label={label}>
      {info.within_window ? "Open" : "Closed"} (until {info.window_ends})
    </Row>
  );
}

export default function RefundDetail({ item, onDecided }) {
  const { expire } = useAuth();
  const [choice, setChoice] = useState("");
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [outcome, setOutcome] = useState("");

  const eligibility = item.eligibility ?? {};
  const pending = item.status === "pending";
  const noteMissing = choice === "reject" && note.trim().length === 0;
  const canReview = pending && choice !== "" && !noteMissing && !busy;

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      const result = await api.decideRefund(item.id, choice, note.trim());
      setOutcome(NOTICE[result.customer_notification] ?? "Decision saved.");
      setConfirming(false);
      onDecided(result);
    } catch (err) {
      if (isAuthError(err)) {
        expire();
      } else {
        setError(describeError(err));
        setConfirming(false);
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="detail" aria-label={`Refund request for ${item.order_number}`}>
      <h2>{item.order_number}</h2>
      <dl>
        <Row label="Customer">{item.customer_email}</Row>
        <Row label="Amount">BDT {item.amount}</Row>
        <Row label="Status"><span className={`chip chip-${item.status}`}>{item.status}</span></Row>
        <Row label="Requested">{when(item.created_at)}</Row>
        {/* Customer-লেখা লেখা: শুধু plain text */}
        <Row label="Customer's reason"><span className="user-text">{item.reason}</span></Row>
      </dl>

      <h3>Eligibility when requested</h3>
      <dl>
        <Row label="Delivered">
          {eligibility.delivered_at ? when(eligibility.delivered_at) : "—"}
          {typeof eligibility.days_since_delivery === "number"
            ? ` (${eligibility.days_since_delivery} days ago)`
            : ""}
        </Row>
        <Window label="Damaged, defective or wrong item" info={eligibility.damaged_defective_or_wrong_item} />
        <Window label="Change of mind (unopened)" info={eligibility.change_of_mind_unopened} />
        <Row label="Payment received">{eligibility.payment_received ? "Yes" : "No"}</Row>
      </dl>

      {!pending && (
        <>
          <h3>Decision</h3>
          <dl>
            <Row label="Decided by">{item.decided_by ?? "—"}</Row>
            <Row label="Decided at">{when(item.decided_at)}</Row>
            <Row label="Note shown to the customer"><span className="user-text">{item.note || "—"}</span></Row>
            <Row label="Customer notification">{item.notify_status}</Row>
          </dl>
        </>
      )}

      {outcome && <p role="status" className="success">{outcome}</p>}
      {error && <div role="alert" className="alert">{error}</div>}

      {pending && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (canReview) setConfirming(true);
          }}
        >
          <fieldset disabled={busy || confirming}>
            <legend>Your decision</legend>
            <label>
              <input type="radio" name="decision" value="approve"
                checked={choice === "approve"} onChange={() => setChoice("approve")} />{" "}
              Approve the refund (marks the payment as refunded)
            </label>
            <label>
              <input type="radio" name="decision" value="reject"
                checked={choice === "reject"} onChange={() => setChoice("reject")} />{" "}
              Reject
            </label>
            <label htmlFor="note">
              Note (the customer will see this){choice === "reject" ? " — required" : ""}
            </label>
            <textarea id="note" rows={3} maxLength={NOTE_MAX} value={note}
              onChange={(event) => setNote(event.target.value)} />
            <span className="counter">{NOTE_MAX - note.length} characters left</span>
          </fieldset>
          {!confirming && (
            <button type="submit" className="primary" disabled={!canReview}>Review decision</button>
          )}
        </form>
      )}

      {pending && confirming && (
        <div className="confirm" role="group" aria-label="Confirm decision">
          <p>
            {choice === "approve"
              ? `You are about to approve a refund of BDT ${item.amount} for ${item.order_number}. This cannot be undone.`
              : `You are about to reject the refund request for ${item.order_number}. The customer will see your note.`}
          </p>
          <button type="button" className="primary" onClick={confirm} disabled={busy}>
            {busy ? "Saving…" : choice === "approve" ? "Confirm approval" : "Confirm rejection"}
          </button>
          <button type="button" className="link" onClick={() => setConfirming(false)} disabled={busy}>
            Back
          </button>
        </div>
      )}
    </article>
  );
}