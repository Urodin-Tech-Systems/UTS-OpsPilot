"use client";

import { useState, type FormEvent } from "react";

import type { MemberInput, MemberRole } from "@/lib/inventory";

const ROLE_LABELS: Record<MemberRole, string> = {
  owner: "Owner",
  admin: "Admin",
  member: "Member",
  viewer: "Viewer",
};

type Props = {
  // Roles the signed-in administrator is permitted to assign (server-enforced).
  assignableRoles: MemberRole[];
  saving: boolean;
  formError: string | null;
  fieldErrors: Record<string, string>;
  onSubmit: (input: MemberInput) => void;
  onCancel: () => void;
};

export function MemberForm({
  assignableRoles,
  saving,
  formError,
  fieldErrors,
  onSubmit,
  onCancel,
}: Props) {
  const [identitySubject, setIdentitySubject] = useState("");
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState<MemberRole>(
    assignableRoles.includes("member") ? "member" : assignableRoles[0],
  );
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const titleId = "member-invite-title";

  function clearError(field: string) {
    if (!localErrors[field]) return;
    setLocalErrors((current) => {
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  function validate(): MemberInput | null {
    const errors: Record<string, string> = {};
    const trimmedSubject = identitySubject.trim();
    const trimmedEmail = email.trim();
    const trimmedName = displayName.trim();
    if (!trimmedSubject) errors.identity_subject = "Enter the identity subject.";
    if (trimmedSubject.length > 255) {
      errors.identity_subject = "Use 255 characters or fewer.";
    }
    if (!trimmedEmail) errors.email = "Enter an email address.";
    if (trimmedEmail.length > 320) {
      errors.email = "Use 320 characters or fewer.";
    }
    if (trimmedName.length > 160) {
      errors.display_name = "Use 160 characters or fewer.";
    }
    setLocalErrors(errors);
    if (Object.keys(errors).length > 0) return null;
    return {
      identity_subject: trimmedSubject,
      email: trimmedEmail,
      display_name: trimmedName || null,
      role,
    };
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = validate();
    if (input) onSubmit(input);
  }

  const subjectError = localErrors.identity_subject ?? fieldErrors.identity_subject;
  const emailError = localErrors.email ?? fieldErrors.email;
  const displayNameError = localErrors.display_name ?? fieldErrors.display_name;

  return (
    <form
      className="inventory-form"
      aria-labelledby={titleId}
      onSubmit={handleSubmit}
      noValidate
    >
      <div className="inventory-form-heading">
        <h3 id={titleId}>Invite member</h3>
        <p>
          Creates an invited membership for a known identity subject. The
          person completes sign-in through your identity provider; account
          linking stays an operator provisioning step.
        </p>
      </div>

      {formError ? (
        <p className="inventory-form-error" role="alert">
          {formError}
        </p>
      ) : null}

      <div className="inventory-form-grid">
        <div className="inventory-field">
          <label htmlFor="member-identity-subject">Identity subject</label>
          <input
            id="member-identity-subject"
            name="identity_subject"
            value={identitySubject}
            maxLength={255}
            required
            autoFocus
            aria-invalid={subjectError ? true : undefined}
            aria-describedby={subjectError ? "member-subject-error" : undefined}
            onChange={(event) => {
              setIdentitySubject(event.target.value);
              clearError("identity_subject");
            }}
          />
          {subjectError ? (
            <p id="member-subject-error" className="inventory-field-error">
              {subjectError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="member-email">Email</label>
          <input
            id="member-email"
            name="email"
            type="email"
            value={email}
            maxLength={320}
            required
            aria-invalid={emailError ? true : undefined}
            aria-describedby={emailError ? "member-email-error" : undefined}
            onChange={(event) => {
              setEmail(event.target.value);
              clearError("email");
            }}
          />
          {emailError ? (
            <p id="member-email-error" className="inventory-field-error">
              {emailError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="member-display-name">Display name (optional)</label>
          <input
            id="member-display-name"
            name="display_name"
            value={displayName}
            maxLength={160}
            aria-invalid={displayNameError ? true : undefined}
            aria-describedby={
              displayNameError ? "member-display-name-error" : undefined
            }
            onChange={(event) => {
              setDisplayName(event.target.value);
              clearError("display_name");
            }}
          />
          {displayNameError ? (
            <p id="member-display-name-error" className="inventory-field-error">
              {displayNameError}
            </p>
          ) : null}
        </div>

        <div className="inventory-field">
          <label htmlFor="member-role">Role</label>
          <select
            id="member-role"
            name="role"
            value={role}
            onChange={(event) => setRole(event.target.value as MemberRole)}
          >
            {assignableRoles.map((candidate) => (
              <option key={candidate} value={candidate}>
                {ROLE_LABELS[candidate]}
              </option>
            ))}
          </select>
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
          {saving ? "Saving…" : "Send invitation"}
        </button>
      </div>
    </form>
  );
}
