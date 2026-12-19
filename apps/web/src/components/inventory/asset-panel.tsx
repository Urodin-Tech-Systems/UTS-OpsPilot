"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  archiveAsset,
  createAsset,
  errorMessage,
  listAssets,
  listSites,
  restoreAsset,
  updateAsset,
  type Asset,
  type AssetInput,
  type AssetPatch,
  type Site,
} from "@/lib/inventory";

import { AssetForm } from "./asset-form";
import {
  ConfirmDialog,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "./inventory-ui";
import { TransfersPanel } from "./transfers-panel";

type Props = {
  organisationId: string;
  csrf: string;
  canWrite: boolean;
  canManage: boolean;
  siteVersion: number;
  onNotify: (message: string) => void;
  onAccessLost: () => void;
};

type AssetsState =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; items: Asset[]; limit: number; total?: number };

type FormMode = "create" | "edit";
type StatusFilter = "all" | "active" | "maintenance";

const PAGE_SIZE = 20;

const ASSET_TYPE_LABELS: Record<string, string> = {
  server: "Server",
  network: "Network",
  storage: "Storage",
  endpoint: "Endpoint",
  other: "Other",
};

export function AssetPanel({
  organisationId,
  csrf,
  canWrite,
  canManage,
  siteVersion,
  onNotify,
  onAccessLost,
}: Props) {
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [siteFilter, setSiteFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState<AssetsState>({ status: "loading" });
  const [reloadToken, setReloadToken] = useState(0);
  const [sites, setSites] = useState<Site[]>([]);
  const [sitesError, setSitesError] = useState<string | null>(null);
  const [formMode, setFormMode] = useState<FormMode | null>(null);
  const [editingAsset, setEditingAsset] = useState<Asset | null>(null);
  const [selectedAsset, setSelectedAsset] = useState<Asset | null>(null);
  const selectedAssetId = selectedAsset?.id ?? null;
  const [formSaving, setFormSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [confirmation, setConfirmation] = useState<{
    asset: Asset;
    action: "archive" | "restore";
  } | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const requestSequence = useRef(0);

  const loadSites = useCallback(async () => {
    try {
      const result = await listSites(organisationId, { limit: 100, offset: 0 });
      setSites(result.items);
      setSitesError(
        result.items.length === result.limit
          ? "Showing the first 100 sites in the assignment list."
          : null,
      );
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return;
      }
      setSites([]);
      setSitesError("Site options could not be loaded.");
    }
  }, [onAccessLost, organisationId]);

  useEffect(() => {
    void loadSites();
  }, [loadSites, siteVersion]);

  // Debounce free-text search so typing does not fire a request per keystroke.
  useEffect(() => {
    const handle = setTimeout(() => {
      setAppliedSearch(searchInput.trim());
      setOffset(0);
    }, 300);
    return () => clearTimeout(handle);
  }, [searchInput]);

  const load = useCallback(async (): Promise<Asset[]> => {
    const sequence = ++requestSequence.current;
    // Keep the current list mounted during background reloads.
    setState((previous) =>
      previous.status === "ready" ? previous : { status: "loading" },
    );
    try {
      const result = await listAssets(organisationId, {
        status: filter === "all" ? undefined : filter,
        siteId: siteFilter || undefined,
        search: appliedSearch || undefined,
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
      return result.items;
    } catch (error) {
      if (sequence !== requestSequence.current) return [];
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAccessLost();
        return [];
      }
      setState({ status: "error", message: errorMessage(error) });
      return [];
    }
  }, [appliedSearch, filter, offset, onAccessLost, organisationId, siteFilter]);

  useEffect(() => {
    void load();
  }, [load, reloadToken]);

  useEffect(() => {
    if (!selectedAssetId) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSelectedAsset(null);
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedAssetId]);

  const siteNames = useMemo(() => {
    const map = new Map<string, Site>();
    for (const site of sites) map.set(site.id, site);
    return map;
  }, [sites]);

  function retry() {
    setReloadToken((value) => value + 1);
  }

  function changeStatusFilter(value: StatusFilter) {
    setFilter(value);
    setOffset(0);
  }

  function changeSiteFilter(value: string) {
    setSiteFilter(value);
    setOffset(0);
  }

  function clearSearch() {
    setSearchInput("");
    setAppliedSearch("");
    setOffset(0);
  }

  function beginCreate() {
    setEditingAsset(null);
    setFormMode("create");
    setFormError(null);
    setFieldErrors({});
  }

  function beginEdit(asset: Asset) {
    setEditingAsset(asset);
    setFormMode("edit");
    setFormError(null);
    setFieldErrors({});
  }

  function cancelForm() {
    setFormMode(null);
    setEditingAsset(null);
    setFormError(null);
    setFieldErrors({});
  }

  async function submitForm(input: AssetInput, siteChanged: boolean) {
    setFormSaving(true);
    setFormError(null);
    setFieldErrors({});
    try {
      if (formMode === "edit" && editingAsset) {
        const patch: AssetPatch = {
          name: input.name,
          asset_type: input.asset_type,
          status: input.status,
          hostname: input.hostname,
          serial_number: input.serial_number,
        };
        if (siteChanged) patch.site_id = input.site_id;
        await updateAsset(organisationId, editingAsset.id, patch, csrf);
        onNotify("Asset updated.");
      } else {
        await createAsset(organisationId, input, csrf);
        onNotify("Asset created.");
        setFilter("all");
        setSiteFilter("");
        setSearchInput("");
        setAppliedSearch("");
        setOffset(0);
      }
      setFormMode(null);
      setEditingAsset(null);
      void loadSites();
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
        await archiveAsset(organisationId, confirmation.asset.id, csrf);
        onNotify(`Asset "${confirmation.asset.name}" archived.`);
      } else {
        await restoreAsset(organisationId, confirmation.asset.id, csrf);
        onNotify(`Asset "${confirmation.asset.name}" restored.`);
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

  const assets = state.status === "ready" ? state.items : [];
  const total = state.status === "ready" ? state.total : undefined;
  const hasNext =
    state.status === "ready" &&
    (total !== undefined
      ? offset + assets.length < total
      : assets.length === state.limit);
  const pageCount =
    total !== undefined && total > 0 ? Math.ceil(total / PAGE_SIZE) : null;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const canShowAdd = canWrite;

  return (
    <section className="inventory-panel" aria-labelledby="assets-heading">
      <div className="inventory-panel-header">
        <div>
          <h2 id="assets-heading">Assets</h2>
          <p>Infrastructure records, optionally assigned to a site.</p>
        </div>
        {canShowAdd ? (
          <button type="button" className="primary-button" onClick={beginCreate}>
            Add asset
          </button>
        ) : null}
      </div>

      <div className="inventory-toolbar">
        <div className="inventory-field inventory-field-inline">
          <label htmlFor="asset-search">Search</label>
          <input
            id="asset-search"
            type="search"
            value={searchInput}
            placeholder="Name, hostname, serial, type or ID"
            onChange={(event) => setSearchInput(event.target.value)}
          />
        </div>
        {searchInput ? (
          <button
            type="button"
            className="secondary-button"
            onClick={clearSearch}
          >
            Clear search
          </button>
        ) : null}
        <div className="inventory-field inventory-field-inline">
          <label htmlFor="asset-status-filter">Status</label>
          <select
            id="asset-status-filter"
            value={filter}
            onChange={(event) =>
              changeStatusFilter(event.target.value as StatusFilter)
            }
          >
            <option value="all">All assets</option>
            <option value="active">Active</option>
            <option value="maintenance">Maintenance</option>
          </select>
        </div>
        <div className="inventory-field inventory-field-inline">
          <label htmlFor="asset-site-filter">Site</label>
          <select
            id="asset-site-filter"
            value={siteFilter}
            onChange={(event) => changeSiteFilter(event.target.value)}
          >
            <option value="">All sites</option>
            {sites.map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
                {site.status === "archived" ? " (archived)" : ""}
              </option>
            ))}
          </select>
        </div>
      </div>

      {sitesError ? (
        <p className="inventory-hint" role="status">
          {sitesError}
        </p>
      ) : null}

      {formMode ? (
        <AssetForm
          key={editingAsset?.id ?? "new-asset"}
          asset={editingAsset}
          sites={sites}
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

      {state.status === "loading" ? <LoadingState label="Loading assets…" /> : null}

      {state.status === "error" ? (
        <ErrorState message={state.message} onRetry={retry} />
      ) : null}

      {state.status === "ready" && assets.length === 0 ? (
        <EmptyState
          title={
            appliedSearch
              ? "No assets match your search"
              : filter === "all"
                ? "No assets yet"
                : `No ${filter} assets`
          }
          action={
            appliedSearch ? (
              <button
                type="button"
                className="secondary-button"
                onClick={clearSearch}
              >
                Clear search
              </button>
            ) : canWrite && filter === "all" && !siteFilter ? (
              <button type="button" className="secondary-button" onClick={beginCreate}>
                Add the first asset
              </button>
            ) : null
          }
        >
          {appliedSearch
            ? `No assets match \u201C${appliedSearch}\u201D. Try a different term or clear the search.`
            : filter === "all" && !siteFilter
              ? "Add an asset to start recording your infrastructure."
              : "Try another filter to see more assets."}
        </EmptyState>
      ) : null}

      {state.status === "ready" && assets.length > 0 ? (
        <>
          <ul className="inventory-list" aria-label="Assets">
            {assets.map((asset) => {
              const site = asset.site_id ? siteNames.get(asset.site_id) : undefined;
              return (
                <li key={asset.id} className="inventory-record">
                  <div className="inventory-record-main">
                    <div className="inventory-record-title">
                      <h3>{asset.name}</h3>
                      <StatusBadge status={asset.status} />
                    </div>
                    <dl className="inventory-record-meta">
                      <div>
                        <dt>Type</dt>
                        <dd>{ASSET_TYPE_LABELS[asset.asset_type] ?? asset.asset_type}</dd>
                      </div>
                      <div>
                        <dt>Site</dt>
                        <dd>
                          {site
                            ? `${site.name}${site.status === "archived" ? " (archived)" : ""}`
                            : asset.site_id
                              ? "Site unavailable"
                              : "Unassigned"}
                        </dd>
                      </div>
                      {asset.hostname ? (
                        <div>
                          <dt>Hostname</dt>
                          <dd>{asset.hostname}</dd>
                        </div>
                      ) : null}
                      {asset.serial_number ? (
                        <div>
                          <dt>Serial</dt>
                          <dd>{asset.serial_number}</dd>
                        </div>
                      ) : null}
                    </dl>
                  </div>
                  <div className="inventory-record-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      onClick={() => setSelectedAsset(asset)}
                      aria-label={`View details for ${asset.name}`}
                    >
                      View details
                    </button>
                    {canWrite && asset.status !== "archived" ? (
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => beginEdit(asset)}
                        aria-label={`Edit ${asset.name}`}
                      >
                        Edit
                      </button>
                    ) : null}
                    {canManage ? (
                      asset.status === "archived" ? (
                        <button
                          type="button"
                          className="secondary-button"
                          onClick={() => setConfirmation({ asset, action: "restore" })}
                          aria-label={`Restore ${asset.name}`}
                        >
                          Restore
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="secondary-button inventory-danger-text"
                          onClick={() => setConfirmation({ asset, action: "archive" })}
                          aria-label={`Archive ${asset.name}`}
                        >
                          Archive
                        </button>
                      )
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
          {selectedAsset ? (
            <div className="inventory-detail-backdrop" onClick={() => setSelectedAsset(null)}>
              <section
                className="inventory-panel inventory-detail-drawer"
                role="dialog"
                aria-modal="true"
                aria-labelledby="asset-detail-title"
                onClick={(event) => event.stopPropagation()}
              >
                <div className="inventory-panel-header">
                  <div>
                    <p className="eyebrow">ASSET DETAILS</p>
                    <h2 id="asset-detail-title">{selectedAsset.name}</h2>
                    <p className="inventory-record-meta">
                      <StatusBadge status={selectedAsset.status} /> {ASSET_TYPE_LABELS[selectedAsset.asset_type] ?? selectedAsset.asset_type}
                    </p>
                  </div>
                  <button type="button" className="secondary-button" onClick={() => setSelectedAsset(null)}>
                    Close
                  </button>
                </div>
                <dl className="inventory-record-meta asset-detail-meta">
                  <div><dt>Site</dt><dd>{selectedAsset.site_id ? siteNames.get(selectedAsset.site_id)?.name ?? "Site unavailable" : "Unassigned"}</dd></div>
                  <div><dt>Custodian</dt><dd>{selectedAsset.custodian_label ?? "Unassigned"}</dd></div>
                  <div><dt>Hostname</dt><dd>{selectedAsset.hostname ?? "Not recorded"}</dd></div>
                  <div><dt>Serial number</dt><dd>{selectedAsset.serial_number ?? "Not recorded"}</dd></div>
                  <div><dt>Created</dt><dd>{new Date(selectedAsset.created_at).toLocaleString()}</dd></div>
                  <div><dt>Last updated</dt><dd>{new Date(selectedAsset.updated_at).toLocaleString()}</dd></div>
                  <div><dt>Asset reference</dt><dd><code>{selectedAsset.id}</code></dd></div>
                </dl>
                <TransfersPanel
                  organisationId={organisationId}
                  asset={selectedAsset}
                  csrf={csrf}
                  canManage={canManage}
                  sites={sites}
                  onNotify={onNotify}
                  onAccessLost={onAccessLost}
                  onAssetChanged={async () => {
                    const refreshedAssets = await load();
                    setSelectedAsset((current) =>
                      current
                        ? refreshedAssets.find((asset) => asset.id === current.id) ?? current
                        : current,
                    );
                  }}
                />
              </section>
            </div>
          ) : null}
          <div className="inventory-pagination">
            <p>
              {total !== undefined && total > 0
                ? `Showing ${offset + 1}\u2013${offset + assets.length} of ${total} ${total === 1 ? "asset" : "assets"}${pageCount ? ` (page ${currentPage} of ${pageCount})` : ""}.`
                : `Showing ${assets.length} ${assets.length === 1 ? "asset" : "assets"} on this page.`}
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
            confirmation.action === "archive" ? "Archive asset?" : "Restore asset?"
          }
          description={
            confirmation.action === "archive"
              ? `"${confirmation.asset.name}" will become read-only and remain in the inventory record.`
              : `"${confirmation.asset.name}" will become active again. Its site is not restored automatically.`
          }
          confirmLabel={
            confirmation.action === "archive" ? "Archive asset" : "Restore asset"
          }
          busy={actionBusy}
          onConfirm={runConfirmedAction}
          onCancel={() => setConfirmation(null)}
        />
      ) : null}
    </section>
  );
}
