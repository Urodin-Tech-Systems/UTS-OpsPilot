"use client";

import { useEffect, useRef, type ReactNode } from "react";

export type RecordStatus = "active" | "maintenance" | "archived";

const STATUS_LABELS: Record<RecordStatus, string> = {
  active: "Active",
  maintenance: "Maintenance",
  archived: "Archived",
};

export function StatusBadge({ status }: { status: RecordStatus }) {
  return (
    <span className={`inventory-badge inventory-badge-${status}`}>
      {STATUS_LABELS[status]}
    </span>
  );
}

export function LoadingState({ label }: { label: string }) {
  return (
    <p className="inventory-loading" role="status">
      {label}
    </p>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="inventory-error" role="alert">
      <p>{message}</p>
      <button type="button" className="secondary-button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="inventory-empty">
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  );
}

export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  busy,
  onConfirm,
  onCancel,
}: {
  title: string;
  description: string;
  confirmLabel: string;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    cancelRef.current?.focus();
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy) onCancel();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [busy, onCancel]);

  return (
    <div className="inventory-dialog-backdrop">
      <div
        className="inventory-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="inventory-confirm-title"
        aria-describedby="inventory-confirm-description"
      >
        <h2 id="inventory-confirm-title">{title}</h2>
        <p id="inventory-confirm-description">{description}</p>
        <div className="inventory-dialog-actions">
          <button
            ref={cancelRef}
            type="button"
            className="secondary-button"
            onClick={onCancel}
            disabled={busy}
          >
            Cancel
          </button>
          <button
            type="button"
            className="primary-button inventory-danger-button"
            onClick={onConfirm}
            disabled={busy}
          >
            {busy ? "Working…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
