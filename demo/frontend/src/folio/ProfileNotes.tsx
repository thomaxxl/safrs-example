import { useRuntime } from "./runtime";
import { createPortal } from "react-dom";
import { useState, useRef } from "react";
import Close from "@mui/icons-material/CloseRounded";
import Notes from "@mui/icons-material/StickyNote2Outlined";
import { useDataProvider } from "react-admin";

const scopes = {
  company: "Company-wide",
  record: "Document or finding",
  bank: "Bank description contains",
  owner: "Owner transfers",
  supplier: "Supplier note",
  alias: "Supplier name alias",
};
type Scope = keyof typeof scopes;
type Draft = {
  scope: Scope;
  target: string;
  body: string;
  id: string;
  version: number;
};
type Saved = Draft & { outcome: string | null; updated: string };
export function ProfileNotes({
  period,
  code,
  supplier,
  initial = "",
}: {
  period: string;
  code?: string;
  supplier?: string;
  initial?: string;
}) {
  const playbook = useRuntime().mode === "playbook";
  const provider = useDataProvider();
  const ref = useRef<HTMLDialogElement>(null);
  const blank: Draft = {
    scope: supplier ? "supplier" : code ? "record" : "company",
    target: supplier || code || "",
    body: initial,
    id: "",
    version: 0,
  };
  const [draft, set] = useState(blank);
  const [items, list] = useState<Saved[]>([]);
  const [busy, wait] = useState(false);
  const [error, warn] = useState("");
  const [status, notify] = useState("");
  const [dirty, change] = useState(false);
  function discard() {
    return !dirty || window.confirm("Discard your unsaved profile note?");
  }
  function reset(d: Draft) {
    set(d);
    change(false);
    warn("");
    notify("");
  }
  async function refresh() {
    const { data }: { data: Saved[] } = await provider.execute("Period", {
      id: period,
      action: "profile_notes",
      method: "GET",
    });
    list(
      supplier
        ? data.filter(
            (n) =>
              ["supplier", "alias"].includes(n.scope) &&
              n.target.toLowerCase() === supplier.toLowerCase(),
          )
        : data,
    );
  }
  async function open() {
    ref.current?.showModal();
    reset(blank);
    wait(true);
    try {
      await refresh();
    } catch {
      warn("Could not load this company’s notes.");
    } finally {
      wait(false);
    }
  }
  async function save(archived = false) {
    if (archived && !window.confirm("Archive this profile note?"))
      return;
    wait(true);
    warn("");
    notify("");
    try {
      await provider.execute("Period", {
        id: period,
        action: "store_note",
        args: { note: { ...draft, archived } },
      });
      reset({ ...blank, body: "" });
      notify(archived ? "Note archived." : playbook
        ? "Saved for the next playbook run." : "Saved to this client’s profile.");
      try {
        await refresh();
      } catch {
        warn("Saved. Reopen Profile notes to refresh the list.");
      }
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (status === 409)
        return warn("This note changed elsewhere. Reopen Profile notes.");
      if (status === 422)
        return warn("Check the note and its match condition.");
      warn("Could not confirm the save. Reopen Profile notes before retrying.");
    } finally {
      wait(false);
    }
  }
  const valid =
    draft.body.trim() &&
    (["alias", "supplier"].includes(draft.scope)
      ? !!draft.target.trim() &&
        (draft.scope !== "alias" || draft.body.trim().length >= 3)
      : draft.scope === "bank"
        ? draft.target.trim().length >= 3
        : draft.scope !== "record" ||
          (playbook ? /^(DOC|BANK|ACT)-[a-f0-9]{16}$/.test(draft.target.trim()) : !!draft.target.trim()));
  return (
    <>
      <button
        className="profileLaunch"
        title="Profile notes"
        aria-label={
          supplier
            ? "Edit supplier profile"
            : code
              ? "Add profile note for this record"
              : "Profile notes"
        }
        onClick={open}
      >
        <Notes />
        {supplier
          ? "Edit supplier profile"
          : code
            ? "Add profile note"
            : "Profile notes"}
      </button>
      {createPortal(
        <dialog
          className="profileDialog"
          ref={ref}
          aria-label="Company profile notes"
          onCancel={(e) => {
            if (busy || !discard()) e.preventDefault();
          }}
        >
          <div className="profileHead">
            <h2>{supplier || "Profile notes"}</h2>
            <button
              aria-label="Close profile notes"
              disabled={busy}
              onClick={() => {
                if (discard()) ref.current?.close();
              }}
            >
              <Close />
            </button>
          </div>
          <p>
            These notes stay with this company. {playbook
              ? "Each run includes company context in the advice and attaches matching notes to open findings."
              : "Use a record code to keep context with a particular invoice or finding."}{" "}
            Notes do not post entries or close findings.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (valid && !busy) save();
            }}
            onChange={() => {
              change(true);
              notify("");
            }}
          >
            <fieldset disabled={busy}>
              <label>
                Apply to
                <select
                  value={draft.scope}
                  onChange={(e) =>
                    set({
                      ...draft,
                      scope: e.target.value as Scope,
                      target:
                        supplier ||
                        (e.target.value === "record" ? code || "" : ""),
                    })
                  }
                >
                  {Object.entries(scopes)
                    .filter(
                      ([v]) => !supplier || ["alias", "supplier"].includes(v),
                    )
                    .map(([v, label]) => (
                      <option key={v} value={v}>
                        {label}
                      </option>
                    ))}
                </select>
              </label>
              {!supplier &&
                ["supplier", "alias", "record", "bank"].includes(
                  draft.scope,
                ) && (
                  <label>
                    {["supplier", "alias"].includes(draft.scope)
                      ? "Canonical supplier name"
                      : draft.scope === "bank"
                        ? "Text to match"
                        : "Record code"}
                    <input
                      required
                      maxLength={160}
                      placeholder={
                        draft.scope === "bank"
                          ? "Payee or payment description"
                          : playbook ? "DOC-, BANK- or ACT- code" : "Record code for this client"
                      }
                      value={draft.target}
                      onChange={(e) =>
                        set({ ...draft, target: e.target.value })
                      }
                    />
                  </label>
                )}
              <label>
                {draft.scope === "alias"
                  ? "Exact alternate issuer spelling"
                  : "Profile note"}
                <textarea
                  aria-label="Profile note"
                  required
                  maxLength={draft.scope === "alias" ? 160 : 2000}
                  rows={3}
                  value={draft.body}
                  onChange={(e) => set({ ...draft, body: e.target.value })}
                  placeholder={
                    draft.scope === "alias"
                      ? "One exact spelling per alias"
                      : "What should future reviews take into account?"
                  }
                />
              </label>
              <div className="profileActions">
                <button type="submit" className="primary" disabled={!valid}>
                  {draft.id ? "Save changes" : "Save profile note"}
                </button>
                {draft.id && (
                  <>
                    <button
                      type="button"
                      onClick={() => reset({ ...blank, body: "" })}
                    >
                      Cancel edit
                    </button>
                    <button type="button" onClick={() => save(true)}>
                      Archive
                    </button>
                  </>
                )}
              </div>
            </fieldset>
          </form>
          {error && <p role="alert">{error}</p>}
          {status && <p role="status">{status}</p>}
          <h3>Active notes · {items.length}</h3>
          {items.map(
            ({ id, scope, target, body, version, outcome, updated }) => (
              <article key={id}>
                <div className="profileHead">
                  <strong>
                    {scopes[scope]} {target}
                  </strong>
                  <button
                    disabled={busy}
                    onClick={() => {
                      if (discard()) {
                        reset({ id, scope, target, body, version });
                        ref.current?.scrollTo(0, 0);
                      }
                    }}
                  >
                    Edit
                  </button>
                </div>
                <p>{body}</p>
                <small>
                  {outcome || (playbook ? "Pending evaluation for this period" : "Saved for demo review")} · Saved{" "}
                  {new Date(updated).toLocaleDateString()}
                </small>
              </article>
            ),
          )}
        </dialog>,
        document.body,
      )}
    </>
  );
}
