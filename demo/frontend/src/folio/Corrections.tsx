import { useRuntime } from "./runtime";
import { useState, useRef } from "react";
import { createPortal } from "react-dom";
import { useDataProvider } from "react-admin";

const labels = {
  date: "Document date",
  gross: "Gross total",
  currency: "Currency",
  merchant: "Issuer",
  number: "Invoice or receipt number",
};
type Values = Record<string, string>;
export function Corrections({ id, current }: { id: string; current: Values }) {
  const playbook = useRuntime().mode === "playbook";
  const saved = playbook
    ? "Changes saved for the next run."
    : "Correction draft saved. The original document is unchanged.";
  const provider = useDataProvider();
  const ref = useRef<HTMLDialogElement>(null);
  const [values, set] = useState<Values>({});
  const [busy, wait] = useState(false),
    [version, rev] = useState(-1);
  const [message, tell] = useState(""),
    [dirty, change] = useState(false);

  function discard() {
    return !dirty || window.confirm("Discard your changes?");
  }
  async function open() {
    ref.current?.showModal();
    wait(true);
    rev(-1);
    tell("");
    set({});
    change(false);
    try {
      const { data } = await provider.execute("Item", {
        id,
        action: "correction",
        method: "GET",
      });
      const edits = data.values;
      if (edits.gross != null) edits.gross = (edits.gross / 100).toFixed(2);
      set(edits);
      rev(data.version);
      if (data.version !== data.applied)
        tell(saved);
    } catch {
      tell("Could not load profile corrections.");
    } finally {
      wait(false);
    }
  }
  async function save() {
    wait(true);
    tell("");
    const edit: Record<string, string | number> = {};
    for (const [k, v] of Object.entries(values)) {
      if (!v.trim()) continue;
      edit[k] =
        k === "gross"
          ? Math.round(Number(v.replace(",", ".")) * 100)
          : k === "currency"
            ? v.trim().toUpperCase()
            : v.trim();
    }
    try {
      const { data } = await provider.execute("Item", {
        id,
        action: "correct",
        args: { edit: { version, values: edit } },
      });
      rev(data.version);
      change(false);
      tell(saved);
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (status === 409)
        return tell("Another edit was saved. Close and reopen to reload.");
      if (status === 422) return tell("Check the date, currency and amount.");
      tell("Could not confirm the save. Reopen to check.");
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <button className="save" onClick={open}>
        Correct fields
      </button>
      {createPortal(
        <dialog
          className="profileDialog"
          aria-label="Correct document fields"
          ref={ref}
          onCancel={(e) => {
            if (busy || !discard()) e.preventDefault();
          }}
        >
          <div className="profileHead">
            <h2>Correct document fields</h2>
            <button
              disabled={busy}
              onClick={() => {
                if (discard()) ref.current?.close();
              }}
            >
              Close
            </button>
          </div>
          <p>
            {playbook
              ? "Check the original and enter only changes. Clear a saved field to restore extraction on the next run. Changes are saved in the company profile."
              : "Check the original and enter only changes. Clear a field to remove that correction from the draft. The published figures stay unchanged."}
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
          >
            <fieldset disabled={busy || version < 0}>
              {Object.entries(labels).map(([k, label]) => (
                <label key={k}>
                  {label} <small>· Current {current[k] || "missing"}</small>
                  <input
                    aria-label={label}
                    type={k === "date" ? "date" : "text"}
                    maxLength={k === "currency" ? 3 : 150}
                    pattern={
                      k === "gross"
                        ? "[0-9]+([.,][0-9]{1,2})?"
                        : k === "currency"
                          ? "[a-zA-Z]{3}"
                          : undefined
                    }
                    value={values[k] || ""}
                    placeholder={current[k] || "Unconfirmed"}
                    onChange={(e) => {
                      set({ ...values, [k]: e.target.value });
                      change(true);
                      tell("");
                    }}
                  />
                </label>
              ))}
              <button type="submit" className="primary" disabled={!dirty}>
                Save corrections
              </button>
            </fieldset>
          </form>
          {message && <p role="status">{message}</p>}
        </dialog>,
        document.body,
      )}
    </>
  );
}
