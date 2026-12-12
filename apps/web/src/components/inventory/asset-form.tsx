"use client";

import { useState, type FormEvent } from "react";

import type { Asset, AssetInput, AssetType, Site } from "@/lib/inventory";

const ASSET_TYPES: { value: AssetType; label: string }[] = [
  { value: "server", label: "Server" },
  { value: "network", label: "Network" },
  { value: "storage", label: "Storage" },
  { value: "endpoint", label: "Endpoint" },
  { value: "other", label: "Other" },
];

type Props = {
  asset: Asset | null;
  sites: Site[];
  saving: boolean;
  formError: string | null;
  fieldErrors: Record<string, string>;
  onSubmit: (input: AssetInput, siteChanged: boolean) => void;
  onCancel: () => void;
};

export function AssetForm({
  asset,
  sites,
  saving,
  formError,
  fieldErrors,
  onSubmit,
  onCancel,
}: Props) {
  const editing = asset !== null;
  const initialSiteId = asset?.site_id ?? "";
  const [name, setName] = useState(asset?.name ?? "");
  const [assetType, setAssetType] = useState<AssetType>(
    asset?.asset_type ?? "server",
  );
  const [status, setStatus] = useState<"active" | "maintenance">(
    asset?.status === "maintenance" ? "maintenance" : "active",
  );
  const [siteId, setSiteId] = useState(initialSiteId);
  const [hostname, setHostname] = useState(asset?.hostname ?? "");
  const [serialNumber, setSerialNumber] = useState(asset?.serial_number ?? "");
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const titleId = "asset-form-title";

  const activeSites = sites.filter((site) => site.status === "active");
  const currentArchivedSite =
    editing && asset?.site_id
      ? sites.find(
          (site) =>
            site.id === asset.site_id && site.status === "archived",
        )
      : undefined;

  function clearError(field: string) {
    setLocalErrors((previous) => {
      if (!previous[field]) return previous;
      const next = { ...previous };
      delete next[field];
      return next;
    });
  }

  function validate(): AssetInput | null {
    const errors: Record<string, string> = {};
    const trimmedName = name.trim();
    if (!trimmedName) errors.name = "Enter an asset name.";
    if (trimmedName.length > 160) errors.name = "Use 160 characters or fewer.";
    if (hostname.trim().length > 255) {
      errors.hostname = "Use 255 characters or fewer.";
    }
    if (serialNumber.trim().length > 160) {
      errors.serial_number = "Use 160 characters or fewer.";
    }
    setLocalErrors(errors);
    if (Object.keys(errors).length > 0) return null;
    return {
      name: trimmedName,
      asset_type: assetType,
      status,
      site_id: siteId || null,
      hostname: hostname.trim() || null,
      serial_number: serialNumber.trim() || null,
    };
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = validate();
    if (input) onSubmit(input, siteId !== initialSiteId);
  }

  const nameError = localErrors.name ?? fieldErrors.name;
  const hostnameError = localErrors.hostname ?? fieldErrors.hostname;
  const serialError = localErrors.serial_number ?? fieldErrors.serial_number;
  const siteError = fieldErrors.site_id;

  return (
    <form
      className="inventory-form"
      aria-labelledby={titleId}
      onSubmit={handleSubmit}
      noValidate
    >
      <div className="inventory-form-heading">
        <h3 id={titleId}>{editing ? "Edit asset" : "Add asset"}</h3>
        <p>
          {editing
            ? "Update the asset details or assign it to another active site."
            : "Record an infrastructure asset and optionally assign it to a site."}
        </p>
      </div>

      {formError ? (
        <p className="inventory-form-error" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="inventory-form-grid">
        <div className="inventory-field">
          <label htmlFor="asset-name">Asset name</label>
          <input
            id="asset-name"
            name="name"
            value={name}
            maxLength={160}
            required
            autoFocus
            aria-invalid={nameError ? true : undefined}
            aria-describedby={nameError ? "asset-name-error" : undefined}
            onChange={(event) => {
              setName(event.target.value);
              clearError("name");
            }}
          />
          {nameError ? (
            <p id="asset-name-error" className="inventory-field-error">
              {nameError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="asset-type">Asset type</label>
          <select
            id="asset-type"
            name="asset_type"
            value={assetType}
            onChange={(event) => setAssetType(event.target.value as AssetType)}
          >
            {ASSET_TYPES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>

        <div className="inventory-field">
          <label htmlFor="asset-status">Status</label>
          <select
            id="asset-status"
            name="status"
            value={status}
            onChange={(event) =>
              setStatus(event.target.value as "active" | "maintenance")
            }
          >
            <option value="active">Active</option>
            <option value="maintenance">Maintenance</option>
          </select>
        </div>

        <div className="inventory-field">
          <label htmlFor="asset-site">Site (optional)</label>
          <select
            id="asset-site"
            name="site_id"
            value={siteId}
            aria-invalid={siteError ? true : undefined}
            aria-describedby={siteError ? "asset-site-error" : undefined}
            onChange={(event) => setSiteId(event.target.value)}
          >
            <option value="">No site</option>
            {activeSites.map((site) => (
              <option key={site.id} value={site.id}>
                {site.name}
              </option>
            ))}
            {currentArchivedSite ? (
              <option value={currentArchivedSite.id}>
                {currentArchivedSite.name} (archived)
              </option>
            ) : null}
          </select>
          {siteError ? (
            <p id="asset-site-error" className="inventory-field-error">
              {siteError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="asset-hostname">Hostname (optional)</label>
          <input
            id="asset-hostname"
            name="hostname"
            value={hostname}
            maxLength={255}
            aria-invalid={hostnameError ? true : undefined}
            aria-describedby={hostnameError ? "asset-hostname-error" : undefined}
            onChange={(event) => {
              setHostname(event.target.value);
              clearError("hostname");
            }}
          />
          {hostnameError ? (
            <p id="asset-hostname-error" className="inventory-field-error">
              {hostnameError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="asset-serial">Serial number (optional)</label>
          <input
            id="asset-serial"
            name="serial_number"
            value={serialNumber}
            maxLength={160}
            aria-invalid={serialError ? true : undefined}
            aria-describedby={serialError ? "asset-serial-error" : undefined}
            onChange={(event) => {
              setSerialNumber(event.target.value);
              clearError("serial_number");
            }}
          />
          {serialError ? (
            <p id="asset-serial-error" className="inventory-field-error">
              {serialError}
            </p>
          ) : null}
        </div>
      </div>

      <div className="inventory-form-actions">
        <button
          type="button"
          className="secondary-button"
          onClick={onCancel}
          disabled={saving}
        >
          Cancel
        </button>
        <button type="submit" className="primary-button" disabled={saving}>
          {saving ? "Saving…" : editing ? "Save changes" : "Create asset"}
        </button>
      </div>
    </form>
  );
}
