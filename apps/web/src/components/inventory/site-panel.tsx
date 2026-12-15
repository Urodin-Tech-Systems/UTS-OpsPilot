"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  archiveSite,
  createSite,
  errorMessage,
  listSites,
  restoreSite,
  updateSite,
  type Site,
  type SiteInput,
  type SiteStatus,
} from "@/lib/inventory";

import { SiteForm } from "./site-form";
import {
  ConfirmDialog,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "./inventory-ui";

type Props = {
  organisationId: string;
  csrf: string;
  canManage: boolean;
  onSitesChanged: () => void;
  onNotify: (message: string) => void;
  onAccessLost: () => void;
};

type SitesState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; items: Site[]; limit: number; total?: number };

type FormMode = "create" | "edit";

const PAGE_SIZE = 20;

function formatDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function SitePanel({
  organisationId,
  csrf,
  canManage,
  onSitesChanged,
  onNotify,
  onAccessLost,
}: Props) {
  const [filter, setFilter] = useState<"all" | SiteStatus>("all");
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState<SitesState>({ status: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [formMode, setFormMode] = useState<FormMode | null>(null);
  const [editingSite, setEditingSite] = useState<Site | null>(null);
  const [formSaving, setFormSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [confirmation, setConfirmation] = useState<{
    site: Site;
    action: "archive" | "restore";
  } | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const requestSequence = useRef(0);

  const load = useCallback(async () => {
    const sequence = ++requestSequence.current;
    setState({ status: "loading" });
    try {
      const result = await listSites(organisationId, {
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

  function changeFilter(value: "all" | SiteStatus) {
    setFilter(value);
    setOffset(0);
  }

  function beginCreate() {
    setEditingSite(null);
    setFormMode("create");
    setFormError(null);
    setFieldErrors({});
  }

  function beginEdit(site: Site) {
    setEditingSite(site);
    setFormMode("edit");
    setFormError(null);
    setFieldErrors({});
  }

  function cancelForm() {
    setFormMode(null);
    setEditingSite(null);
    setFormError(null);
    setFieldErrors({});
  }

  async function submitForm(input: SiteInput) {
    setFormSaving(true);
    setFormError(null);
    setFieldErrors({});
    try {
      if (formMode === "edit" && editingSite) {
        await updateSite(organisationId, editingSite.id, input, csrf);
        onNotify("Site updated.");
      } else {
        await createSite(organisationId, input, csrf);
        onNotify("Site created.");
        setFilter("all");
        setOffset(0);
      }
      setFormMode(null);
      setEditingSite(null);
      onSitesChanged();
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
    try {
      if (confirmation.action === "archive") {
        await archiveSite(organisationId, confirmation.site.id, csrf);
        onNotify(`Site "${confirmation.site.name}" archived.`);
      } else {
        await restoreSite(organisationId, confirmation.site.id, csrf);
        onNotify(`Site "${confirmation.site.name}" restored.`);
      }
      setConfirmation(null);
      onSitesChanged();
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

  const sites = state.status === "ready" ? state.items : [];
  const total = state.status === "ready" ? state.total : undefined;
  const hasNext =
    state.status === "ready" &&
    (total !== undefined
      ? offset + sites.length < total
      : sites.length === state.limit);
  const pageCount =
    total !== undefined && total > 0 ? Math.ceil(total / PAGE_SIZE) : null;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <section className="inventory-panel" aria-labelledby="sites-heading">
      <div className="inventory-panel-header">
        <div>
          <h2 id="sites-heading">Sites</h2>
          <p>Locations and facilities that group your infrastructure assets.</p>
        </div>
        {canManage ? (
          <button type="button" className="primary-button" onClick={beginCreate}>
            Add site
          </button>
        ) : null}
      </div>

      <div className="inventory-toolbar">
        <div className="inventory-field inventory-field-inline">
          <label htmlFor="site-status-filter">Status</label>
          <select
            id="site-status-filter"
            value={filter}
            onChange={(event) =>
              changeFilter(event.target.value as "all" | SiteStatus)
            }
          >
            <option value="all">All sites</option>
            <option value="active">Active</option>
            <option value="archived">Archived</option>
          </select>
        </div>
      </div>

      {formMode ? (
        <SiteForm
          key={editingSite?.id ?? "new-site"}
          site={editingSite}
          saving={formSaving}
          formError={formError}
          fieldErrors={fieldErrors}
          onSubmit={submitForm}
          onCancel={cancelForm}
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

      {state.status === "loading" ? <LoadingState label="Loading sites…" /> : null}

      {state.status === "error" ? (
        <ErrorState message={state.message} onRetry={retry} />
      ) : null}

      {state.status === "ready" && sites.length === 0 ? (
        <EmptyState
          title={filter === "all" ? "No sites yet" : `No ${filter} sites`}
          action={
            canManage && filter === "all" ? (
              <button type="button" className="secondary-button" onClick={beginCreate}>
                Add the first site
              </button>
            ) : null
          }
        >
          {filter === "all"
            ? "Add a site to group assets by location."
            : "Try another status filter to see more sites."}
        </EmptyState>
      ) : null}

      {state.status === "ready" && sites.length > 0 ? (
        <>
          <ul className="inventory-list" aria-label="Sites">
            {sites.map((site) => (
              <li key={site.id} className="inventory-record">
                <div className="inventory-record-main">
                  <div className="inventory-record-title">
                    <h3>{site.name}</h3>
                    <StatusBadge status={site.status} />
                  </div>
                  <dl className="inventory-record-meta">
                    <div>
                      <dt>Address</dt>
                      <dd>{site.address ?? "Not recorded"}</dd>
                    </div>
                    <div>
                      <dt>Updated</dt>
                      <dd>{formatDate(site.updated_at)}</dd>
                    </div>
                  </dl>
                </div>
                <div className="inventory-record-actions">
                  {canManage && site.status === "active" ? (
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => beginEdit(site)}
                      aria-label={`Edit ${site.name}`}
                    >
                      Edit
                    </button>
                  ) : null}
                  {canManage ? (
                    site.status === "archived" ? (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => setConfirmation({ site, action: "restore" })}
                        aria-label={`Restore ${site.name}`}
                      >
                        Restore
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="secondary-button inventory-danger-text"
                        onClick={() => setConfirmation({ site, action: "archive" })}
                        aria-label={`Archive ${site.name}`}
                      >
                        Archive
                      </button>
                    )
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
          <div className="inventory-pagination">
            <p>
              {total !== undefined && total > 0
                ? `Showing ${offset + 1}\u2013${offset + sites.length} of ${total} ${total === 1 ? "site" : "sites"}${pageCount ? ` (page ${currentPage} of ${pageCount})` : ""}.`
                : `Showing ${sites.length} ${sites.length === 1 ? "site" : "sites"} on this page.`}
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
          title={
            confirmation.action === "archive" ? "Archive site?" : "Restore site?"
          }
          description={
            confirmation.action === "archive"
              ? `"${confirmation.site.name}" will become read-only. Sites with active assets cannot be archived.`
              : `"${confirmation.site.name}" will become active and available for asset assignment.`
          }
          confirmLabel={confirmation.action === "archive" ? "Archive site" : "Restore site"}
          busy={actionBusy}
          onConfirm={runConfirmedAction}
          onCancel={() => setConfirmation(null)}
        />
      ) : null}
    </section>
  );
}
