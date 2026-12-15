"use client";

import { useState, type FormEvent } from "react";

import type { Site, SiteInput } from "@/lib/inventory";

type Props = {
  site: Site | null;
  saving: boolean;
  formError: string | null;
  fieldErrors: Record<string, string>;
  onSubmit: (input: SiteInput) => void;
  onCancel: () => void;
};

export function SiteForm({
  site,
  saving,
  formError,
  fieldErrors,
  onSubmit,
  onCancel,
}: Props) {
  const [name, setName] = useState(site?.name ?? "");
  const [address, setAddress] = useState(site?.address ?? "");
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const titleId = "site-form-title";
  const editing = site !== null;

  function validate(): SiteInput | null {
    const errors: Record<string, string> = {};
    const trimmedName = name.trim();
    const trimmedAddress = address.trim();
    if (!trimmedName) errors.name = "Enter a site name.";
    if (trimmedName.length > 120) errors.name = "Use 120 characters or fewer.";
    if (trimmedAddress.length > 500) {
      errors.address = "Use 500 characters or fewer.";
    }
    setLocalErrors(errors);
    if (Object.keys(errors).length > 0) return null;
    return { name: trimmedName, address: trimmedAddress || null };
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = validate();
    if (input) onSubmit(input);
  }

  const nameError = localErrors.name ?? fieldErrors.name;
  const addressError = localErrors.address ?? fieldErrors.address;

  return (
    <form
      className="inventory-form"
      aria-labelledby={titleId}
      onSubmit={handleSubmit}
      noValidate
    >
      <div className="inventory-form-heading">
        <h3 id={titleId}>{editing ? "Edit site" : "Add site"}</h3>
        <p>
          {editing
            ? "Update the site name or address."
            : "Sites group the infrastructure assets at a location."}
        </p>
      </div>

      {formError ? (
        <p className="inventory-form-error" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="inventory-field">
        <label htmlFor="site-name">Site name</label>
        <input
          id="site-name"
          name="name"
          value={name}
          maxLength={120}
          required
          autoFocus
          aria-invalid={nameError ? true : undefined}
          aria-describedby={nameError ? "site-name-error" : undefined}
          onChange={(event) => {
            setName(event.target.value);
            if (localErrors.name) {
              setLocalErrors((current) => {
                const next = { ...current };
                delete next.name;
                return next;
              });
            }
          }}
        />
        {nameError ? (
          <p id="site-name-error" className="inventory-field-error">
            {nameError}
          </p>
        ) : null}
      </div>

      <div className="inventory-field">
        <label htmlFor="site-address">Address (optional)</label>
        <textarea
          id="site-address"
          name="address"
          value={address}
          maxLength={500}
          rows={3}
          aria-invalid={addressError ? true : undefined}
          aria-describedby={addressError ? "site-address-error" : undefined}
          onChange={(event) => {
            setAddress(event.target.value);
            if (localErrors.address) {
              setLocalErrors((current) => {
                const next = { ...current };
                delete next.address;
                return next;
              });
            }
          }}
        />
        {addressError ? (
          <p id="site-address-error" className="inventory-field-error">
            {addressError}
          </p>
        ) : null}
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
          {saving ? "Saving…" : editing ? "Save changes" : "Create site"}
        </button>
      </div>
    </form>
  );
}
