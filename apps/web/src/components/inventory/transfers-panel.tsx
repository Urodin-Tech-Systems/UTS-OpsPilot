"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import {
  ApiError,
  cancelTransfer,
  completeTransfer,
  errorMessage,
  initiateTransfer,
  listMembers,
  listTransfers,
  type Asset,
  type AssetTransfer,
  type Member,
  type Site,
} from "@/lib/inventory";

import { EmptyState, ErrorState, LoadingState } from "./inventory-ui";

type Props = {
  organisationId: string;
  asset: Asset;
  csrf: string;
  canManage: boolean;
  sites: Site[];
  onNotify: (message: string) => void;
  onAccessLost: () => void;
  onAssetChanged: () => void;
};

type TransfersState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; items: AssetTransfer[] };

const UNCHANGED = "__unchanged__";
const UNASSIGNED = "__unassigned__";

type TransferReview = {
  input: {
    to_custodian_member_id?: string | null;
    to_site_id?: string | null;
    notes?: string | null;
  };
  custodianSummary: string;
  siteSummary: string;
};

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function memberLabel(member: Member): string {
  return member.display_name ?? member.email;
}

function custodianText(
  memberId: string | null,
  label: string | null,
  memberList: Member[] | null,
): string {
  if (!memberId) return "Unassigned";
  if (label) return label;
  const found = memberList?.find((m) => m.id === memberId);
  return found ? memberLabel(found) : "Assigned member";
}

export function TransfersPanel({
  organisationId,
  asset,
  csrf,
  canManage,
  sites,
  onNotify,
  onAccessLost,
  onAssetChanged,
}: Props) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<TransfersState>({ status: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [members, setMembers] = useState<Member[] | null>(null);
  const [toCustodian, setToCustodian] = useState(UNCHANGED);
  const [toSite, setToSite] = useState(UNCHANGED);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [review, setReview] = useState<TransferReview | null>(null);
  const [busyTransferId, setBusyTransferId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState({ status: "loading" });
    try {
      const result = await listTransfers(organisationId, asset.id);
      setState({ status: "ready", items: result.items });
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setState({ status: "error", message: errorMessage(error) });
    }
  }, [asset.id, onAccessLost, organisationId]);

  useEffect(() => {
    if (!open) return;
    void load();
  }, [open, load, reloadToken]);

  useEffect(() => {
    if (!open || !canManage) return;
    let cancelled = false;
    void (async () => {
      try {
        const result = await listMembers(organisationId, {
          status: "active",
          limit: 100,
          offset: 0,
        });
        if (!cancelled) setMembers(result.items);
      } catch {
        if (!cancelled) setMembers(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [open, canManage, organisationId]);

  function submitInitiate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError(null);
    const input: TransferReview["input"] = {};
    if (toCustodian !== UNCHANGED) {
      input.to_custodian_member_id =
        toCustodian === UNASSIGNED ? null : toCustodian;
    }
    if (toSite !== UNCHANGED) {
      input.to_site_id = toSite === UNASSIGNED ? null : toSite;
    }
    if (!("to_custodian_member_id" in input) && !("to_site_id" in input)) {
      setActionError("Choose a new custodian or site to start a transfer.");
      setReview(null);
      return;
    }
    const trimmed = notes.trim();
    input.notes = trimmed ? trimmed : null;
    const currentCustodianText = custodianText(
      asset.custodian_member_id,
      asset.custodian_label,
      members,
    );
    const destinationCustodian =
      toCustodian === UNCHANGED
        ? `${currentCustodianText} (unchanged)`
        : toCustodian === UNASSIGNED
          ? "Unassigned"
          : custodianText(toCustodian, null, members);
    const currentSite = sites.find((s) => s.id === asset.site_id);
    const currentSiteText = asset.site_id
      ? (currentSite?.name ?? "Site unavailable")
      : "Unassigned";
    const destinationSite =
      toSite === UNCHANGED
        ? `${currentSiteText} (unchanged)`
        : toSite === UNASSIGNED
          ? "Unassigned"
          : (sites.find((s) => s.id === toSite)?.name ?? "Site unavailable");
    setReview({
      input,
      custodianSummary: `${currentCustodianText} \u2192 ${destinationCustodian}`,
      siteSummary: `${currentSiteText} \u2192 ${destinationSite}`,
    });
  }

  async function confirmInitiate() {
    if (!review) return;
    setSaving(true);
    setActionError(null);
    try {
      await initiateTransfer(organisationId, asset.id, review.input, csrf);
      onNotify(`Transfer initiated for "${asset.name}". Complete it to apply the change.`);
      setNotes("");
      setToCustodian(UNCHANGED);
      setToSite(UNCHANGED);
      setReview(null);
      setReloadToken((v) => v + 1);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setActionError(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  async function runAction(transfer: AssetTransfer, action: "complete" | "cancel") {
    setBusyTransferId(transfer.id);
    setActionError(null);
    try {
      if (action === "complete") {
        await completeTransfer(organisationId, asset.id, transfer.id, csrf);
        onNotify(`Transfer completed for "${asset.name}".`);
        onAssetChanged();
      } else {
        await cancelTransfer(organisationId, asset.id, transfer.id, csrf);
        onNotify(`Transfer cancelled for "${asset.name}".`);
      }
      setReloadToken((v) => v + 1);
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setActionError(errorMessage(error));
      setReloadToken((v) => v + 1);
    } finally {
      setBusyTransferId(null);
    }
  }

  const transfers = state.status === "ready" ? state.items : [];
  const latestCompleted = transfers.find((t) => t.status === "completed");
  const currentCustodian = custodianText(
    asset.custodian_member_id,
    asset.custodian_label ?? latestCompleted?.to_custodian_label ?? null,
    members,
  );
  const activeSites = sites.filter((s) => s.status === "active");

  return (
    <div className="transfers-panel">
      <button
        type="button"
        className="secondary-button"
        aria-expanded={open}
        aria-label={`Transfers for ${asset.name}`}
        onClick={() => setOpen((v) => !v)}
      >
        {open ? "Hide transfers" : "Transfers"}
      </button>
      <p className="inventory-hint">
        Custodian: <strong>{currentCustodian}</strong>
      </p>
      {open ? (
        <div className="transfers-panel-body">
          {actionError ? (
            <div className="inventory-error" role="alert">
              <p>{actionError}</p>
            </div>
          ) : null}

          {canManage && asset.status !== "archived" ? (
            <form
              className="inventory-form transfer-initiate-form"
              aria-label={`Initiate transfer for ${asset.name}`}
              onSubmit={submitInitiate}
            >
              <div className="inventory-field">
                <label htmlFor={`transfer-custodian-${asset.id}`}>New custodian</label>
                <select
                  id={`transfer-custodian-${asset.id}`}
                  value={toCustodian}
                  onChange={(e) => {
                    setToCustodian(e.target.value);
                    setReview(null);
                  }}
                >
                  <option value={UNCHANGED}>Keep current custodian</option>
                  <option value={UNASSIGNED}>Unassign custodian</option>
                  {(members ?? []).map((member) => (
                    <option key={member.id} value={member.id}>
                      {memberLabel(member)}
                    </option>
                  ))}
                </select>
              </div>
              <div className="inventory-field">
                <label htmlFor={`transfer-site-${asset.id}`}>New site</label>
                <select
                  id={`transfer-site-${asset.id}`}
                  value={toSite}
                  onChange={(e) => {
                    setToSite(e.target.value);
                    setReview(null);
                  }}
                >
                  <option value={UNCHANGED}>Keep current site</option>
                  <option value={UNASSIGNED}>Unassign site</option>
                  {activeSites.map((site) => (
                    <option key={site.id} value={site.id}>
                      {site.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="inventory-field transfer-notes-field">
                <label htmlFor={`transfer-notes-${asset.id}`}>Notes (optional)</label>
                <input
                  id={`transfer-notes-${asset.id}`}
                  value={notes}
                  maxLength={500}
                  onChange={(e) => {
                    setNotes(e.target.value);
                    setReview(null);
                  }}
                />
              </div>
              <div className="transfer-form-actions">
                <button type="submit" className="primary-button" disabled={saving}>
                  Review transfer
                </button>
              </div>
              {members === null ? (
                <p className="inventory-hint" role="status">
                  Custodian options could not be loaded; site-only transfers still work.
                </p>
              ) : null}
            </form>
          ) : null}

          {review ? (
            <div className="transfer-review" role="status">
              <p>
                <strong>Review this transfer for &ldquo;{asset.name}&rdquo;:</strong>{" "}
                custodian {review.custodianSummary}; site {review.siteSummary}.
                Initiating creates a pending transfer &mdash; nothing changes until
                it is completed.
              </p>
              <div className="transfer-review-actions">
                <button
                  type="button"
                  className="primary-button"
                  disabled={saving}
                  onClick={() => void confirmInitiate()}
                >
                  {saving ? "Initiating\u2026" : "Confirm transfer"}
                </button>
                <button
                  type="button"
                  className="secondary-button"
                  disabled={saving}
                  onClick={() => setReview(null)}
                >
                  Back to form
                </button>
              </div>
            </div>
          ) : null}

          {state.status === "loading" ? (
            <LoadingState label="Loading transfers\u2026" />
          ) : null}
          {state.status === "error" ? (
            <ErrorState
              message={state.message}
              onRetry={() => setReloadToken((v) => v + 1)}
            />
          ) : null}
          {state.status === "ready" && transfers.length === 0 ? (
            <EmptyState title="No transfers yet">
              Custody and site changes for this asset will be recorded here.
            </EmptyState>
          ) : null}
          {state.status === "ready" && transfers.length > 0 ? (
            <ul className="inventory-list" aria-label={`Transfers for ${asset.name}`}>
              {transfers.map((transfer) => (
                <li key={transfer.id} className="inventory-record">
                  <div className="inventory-record-main">
                    <div className="inventory-record-title">
                      <h4>{transfer.status}</h4>
                    </div>
                    <dl className="inventory-record-meta">
                      <div>
                        <dt>Custodian</dt>
                        <dd>
                          {custodianText(transfer.from_custodian_member_id, transfer.from_custodian_label, members)}
                          {" \u2192 "}
                          {custodianText(transfer.to_custodian_member_id, transfer.to_custodian_label, members)}
                        </dd>
                      </div>
                      <div>
                        <dt>Site</dt>
                        <dd>
                          {transfer.from_site_label ?? (transfer.from_site_id ? "Site unavailable" : "Unassigned")}
                          {" \u2192 "}
                          {transfer.to_site_label ?? (transfer.to_site_id ? "Site unavailable" : "Unassigned")}
                        </dd>
                      </div>
                      <div>
                        <dt>Initiated by</dt>
                        <dd>{transfer.initiated_by_label ?? "Unknown member"}</dd>
                      </div>
                      <div>
                        <dt>Initiated</dt>
                        <dd>{formatDateTime(transfer.created_at)}</dd>
                      </div>
                      {transfer.completed_at ? (
                        <div>
                          <dt>Completed</dt>
                          <dd>{formatDateTime(transfer.completed_at)}</dd>
                        </div>
                      ) : null}
                      {transfer.cancelled_at ? (
                        <div>
                          <dt>Cancelled</dt>
                          <dd>{formatDateTime(transfer.cancelled_at)}</dd>
                        </div>
                      ) : null}
                      {transfer.completed_by_label ? (
                        <div>
                          <dt>Completed by</dt>
                          <dd>{transfer.completed_by_label}</dd>
                        </div>
                      ) : null}
                      {transfer.cancelled_by_label ? (
                        <div>
                          <dt>Cancelled by</dt>
                          <dd>{transfer.cancelled_by_label}</dd>
                        </div>
                      ) : null}
                      {transfer.notes ? (
                        <div>
                          <dt>Notes</dt>
                          <dd>{transfer.notes}</dd>
                        </div>
                      ) : null}
                    </dl>
                  </div>
                  {canManage && transfer.status === "pending" ? (
                    <div className="inventory-record-actions">
                      <button
                        type="button"
                        className="primary-button"
                        disabled={busyTransferId === transfer.id}
                        aria-label={`Complete transfer for ${asset.name}`}
                        onClick={() => void runAction(transfer, "complete")}
                      >
                        Complete transfer
                      </button>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={busyTransferId === transfer.id}
                        aria-label={`Cancel transfer for ${asset.name}`}
                        onClick={() => void runAction(transfer, "cancel")}
                      >
                        Cancel transfer
                      </button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
