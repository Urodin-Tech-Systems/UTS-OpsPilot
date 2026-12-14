"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  createMember,
  errorMessage,
  listMembers,
  updateMember,
  type Member,
  type MemberInput,
  type MemberRole,
  type MemberStatus,
} from "@/lib/inventory";

import { MemberForm } from "./member-form";
import {
  ConfirmDialog,
  EmptyState,
  ErrorState,
  LoadingState,
} from "../inventory/inventory-ui";

type Props = {
  organisationId: string;
  csrf: string;
  actorRole: string;
  canInvite: boolean;
  canManage: boolean;
  onNotify: (message: string) => void;
  onAccessLost: () => void;
};

type MembersState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; items: Member[]; limit: number; total?: number };

type Confirmation =
  | { member: Member; action: "suspend" | "reactivate" | "remove" }
  | { member: Member; action: "role"; role: MemberRole };

const PAGE_SIZE = 20;

const ROLE_LABELS: Record<MemberRole, string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};

const STATUS_LABELS: Record<MemberStatus, string> = {
  active: "Active",
  invited: "Invited",
  suspended: "Suspended",
  removed: "Removed",
};

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function memberLabel(member: Member): string {
  return member.display_name ?? member.email;
}

export function MemberPanel({
  organisationId,
  csrf,
  actorRole,
  canInvite,
  canManage,
  onNotify,
  onAccessLost,
}: Props) {
  const [filter, setFilter] = useState<"all" | MemberStatus>("all");
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState<MembersState>({ status: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [showInviteForm, setShowInviteForm] = useState(false);
  const [formSaving, setFormSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const requestSequence = useRef(0);

  const isOwner = actorRole === "owner";
  const assignableRoles: MemberRole[] = isOwner
    ? ["owner", "admin", "member", "viewer"]
    : ["member", "viewer"];

  const load = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setState({ status: "loading" });
    try {
      const result = await listMembers(organisationId, {
        status: filter === "all" ? undefined : filter,
        limit: PAGE_SIZE,
        offset,
      });
      if (sequence === requestSequence.current) {
        setState({
          status: "ready",
          items: result.items,
          limit: result.limit,
          total: result.total,
        });
      }
    } catch (error) {
      if (sequence !== requestSequence.current) return;
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setState({ status: "error", message: errorMessage(error) });
    }
  }, [filter, offset, onAccessLost, organisationId]);

  useEffect(() => {
    void load();
  }, [load, reloadToken]);

  function retry() {
    setReloadToken((value) => value + 1);
  }

  function changeFilter(value: "all" | MemberStatus) {
    setFilter(value);
    setOffset(0);
  }

  function isManageable(member: Member): boolean {
    if (!canManage || member.is_self) return false;
    if (isOwner) return true;
    return member.role === "member" || member.role === "viewer";
  }

  async function submitInvite(input: MemberInput) {
    setFormSaving(true);
    setFormError(null);
    setFieldErrors({});
    try {
      await createMember(organisationId, input, csrf);
      onNotify("Member invited.");
      setShowInviteForm(false);
      setFilter("all");
      setOffset(0);
      await load();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      if (error instanceof ApiError) {
        setFieldErrors(error.fieldErrors);
      }
      setFormError(errorMessage(error));
    } finally {
      setFormSaving(false);
    }
  }

  async function runConfirmedAction() {
    if (!confirmation) return;
    setActionBusy(true);
    setActionError(null);
    const { member, action } = confirmation;
    try {
      if (action === "role") {
        await updateMember(organisationId, member.id, { role: confirmation.role }, csrf);
        onNotify(`Role for ${memberLabel(member)} set to ${ROLE_LABELS[confirmation.role]}.`);
      } else if (action === "suspend") {
        await updateMember(organisationId, member.id, { status: "suspended" }, csrf);
        onNotify(`${memberLabel(member)} suspended.`);
      } else if (action === "reactivate") {
        await updateMember(organisationId, member.id, { status: "active" }, csrf);
        onNotify(`${memberLabel(member)} reactivated.`);
      } else {
        await updateMember(organisationId, member.id, { status: "removed" }, csrf);
        onNotify(`${memberLabel(member)} removed.`);
      }
      setConfirmation(null);
      await load();
    } catch (error) {
      setConfirmation(null);
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setActionError(errorMessage(error));
    } finally {
      setActionBusy(false);
    }
  }

  function confirmationCopy(): { title: string; description: string; label: string } {
    if (!confirmation) return { title: "", description: "", label: "" };
    const label = memberLabel(confirmation.member);
    if (confirmation.action === "role") {
      return {
        title: "Change member role?",
        description: `${label} will become a ${ROLE_LABELS[confirmation.role]}. Access changes take effect immediately.`,
        label: "Change role",
      };
    }
    if (confirmation.action === "suspend") {
      return {
        title: "Suspend member?",
        description: `${label} will lose access until reactivated. Their membership history is kept.`,
        label: "Suspend member",
      };
    }
    if (confirmation.action === "reactivate") {
      return {
        title: "Reactivate member?",
        description: `${label} will regain access with their current role.`,
        label: "Reactivate",
      };
    }
    return {
      title: "Remove member?",
      description: `${label} will lose access permanently. This is recorded in the audit trail and cannot be undone here.`,
      label: "Remove member",
    };
  }

  const members = state.status === "ready" ? state.items : [];
  const total = state.status === "ready" ? state.total : undefined;
  const hasNext =
    state.status === "ready" &&
    (total !== undefined
      ? offset + members.length < total
      : members.length === state.limit);
  const pageCount =
    total !== undefined && total > 0 ? Math.ceil(total / PAGE_SIZE) : null;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const copy = confirmationCopy();

  return (
    <section className="inventory-panel" aria-labelledby="members-heading">
      <div className="inventory-panel-header">
        <div>
          <h2 id="members-heading">Members</h2>
          <p>People with access to this organisation and their roles.</p>
        </div>
        {canInvite ? (
          <button
            type="button"
            className="primary-button"
            onClick={() => {
              setFormError(null);
              setFieldErrors({});
              setShowInviteForm((value) => !value);
            }}
          >
            Invite member
          </button>
        ) : null}
      </div>

      <div className="inventory-toolbar">
        <div className="inventory-field inventory-field-inline">
          <label htmlFor="member-status-filter">Status</label>
          <select
            id="member-status-filter"
            value={filter}
            onChange={(event) =>
              changeFilter(event.target.value as "all" | MemberStatus)
            }
          >
            <option value="all">All members</option>
            <option value="active">Active</option>
            <option value="invited">Invited</option>
            <option value="suspended">Suspended</option>
            <option value="removed">Removed</option>
          </select>
        </div>
      </div>

      {showInviteForm && canInvite ? (
        <MemberForm
          assignableRoles={assignableRoles}
          saving={formSaving}
          formError={formError}
          fieldErrors={fieldErrors}
          onSubmit={submitInvite}
          onCancel={() => setShowInviteForm(false)}
        />
      ) : null}

      {actionError ? (
        <div className="inventory-error" role="alert">
          <p>{actionError}</p>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setActionError(null)}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {state.status === "loading" ? <LoadingState label="Loading members…" /> : null}

      {state.status === "error" ? (
        <ErrorState message={state.message} onRetry={retry} />
      ) : null}

      {state.status === "ready" && members.length === 0 ? (
        <EmptyState
          title={filter === "all" ? "No members yet" : `No ${filter} members`}
          action={
            canInvite && filter === "all" ? (
              <button
                type="button"
                className="secondary-button"
                onClick={() => setShowInviteForm(true)}
              >
                Invite the first member
              </button>
            ) : null
          }
        >
          {filter === "all"
            ? "Invite a member to give someone access to this organisation."
            : "Try another status filter to see more members."}
        </EmptyState>
      ) : null}

      {state.status === "ready" && members.length > 0 ? (
        <>
          <ul className="inventory-list" aria-label="Members">
            {members.map((member) => {
              const label = memberLabel(member);
              const manageable = isManageable(member);
              return (
                <li key={member.id} className="inventory-record">
                  <div className="inventory-record-main">
                    <div className="inventory-record-title">
                      <h3>{label}</h3>
                      <span className={`inventory-badge inventory-badge-${member.status}`}>
                        {STATUS_LABELS[member.status]}
                      </span>
                      {member.is_self ? (
                        <span className="inventory-badge">You</span>
                      ) : null}
                    </div>
                    <dl className="inventory-record-meta">
                      <div>
                        <dt>Email</dt>
                        <dd>{member.email}</dd>
                      </div>
                      <div>
                        <dt>Role</dt>
                        <dd>{ROLE_LABELS[member.role]}</dd>
                      </div>
                      <div>
                        <dt>Sign-in account</dt>
                        <dd>{member.linked ? "Linked" : "Not linked yet"}</dd>
                      </div>
                      <div>
                        <dt>Updated</dt>
                        <dd>{formatDate(member.updated_at)}</dd>
                      </div>
                    </dl>
                  </div>
                  {manageable ? (
                    <div className="inventory-record-actions member-actions">
                      <div className="inventory-field inventory-field-inline">
                        <label htmlFor={`member-role-${member.id}`}>
                          Role for {label}
                        </label>
                        <select
                          id={`member-role-${member.id}`}
                          value={member.role}
                          aria-label={`Role for ${label}`}
                          onChange={(event) =>
                            setConfirmation({
                              member,
                              action: "role",
                              role: event.target.value as MemberRole,
                            })
                          }
                        >
                          {assignableRoles.map((candidate) => (
                            <option key={candidate} value={candidate}>
                              {ROLE_LABELS[candidate]}
                            </option>
                          ))}
                        </select>
                      </div>
                      {member.status === "suspended" ? (
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() =>
                            setConfirmation({ member, action: "reactivate" })
                          }
                          aria-label={`Reactivate ${label}`}
                        >
                          Reactivate
                        </button>
                      ) : member.status !== "removed" ? (
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() =>
                            setConfirmation({ member, action: "suspend" })
                          }
                          aria-label={`Suspend ${label}`}
                        >
                          Suspend
                        </button>
                      ) : null}
                      {member.status !== "removed" ? (
                        <button
                          type="button"
                          className="secondary-button inventory-danger-text"
                          onClick={() =>
                            setConfirmation({ member, action: "remove" })
                          }
                          aria-label={`Remove ${label}`}
                        >
                          Remove
                        </button>
                      ) : null}
                    </div>
                  ) : null}
                </li>
              );
            })}
          </ul>
          <div className="inventory-pagination">
            <p>
              {total !== undefined && total > 0
                ? `Showing ${offset + 1}\u2013${offset + members.length} of ${total} ${total === 1 ? "member" : "members"}${pageCount ? ` (page ${currentPage} of ${pageCount})` : ""}.`
                : `Showing ${members.length} ${members.length === 1 ? "member" : "members"} on this page.`}
            </p>
            <div>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
              >
                Previous
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setOffset(offset + PAGE_SIZE)}
                disabled={!hasNext}
              >
                Next
              </button>
            </div>
          </div>
        </>
      ) : null}

      {confirmation ? (
        <ConfirmDialog
          title={copy.title}
          description={copy.description}
          confirmLabel={copy.label}
          busy={actionBusy}
          onConfirm={runConfirmedAction}
          onCancel={() => setConfirmation(null)}
        />
      ) : null}
    </section>
  );
}
