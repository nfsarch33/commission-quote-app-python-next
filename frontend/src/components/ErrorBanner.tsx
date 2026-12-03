"use client";

export type ErrorBannerProps = {
  message: string;
  requestId?: string;
  onRetry: () => void;
};

export function ErrorBanner({ message, requestId, onRetry }: ErrorBannerProps) {
  return (
    <div role="alert" className="error-banner">
      <p className="error-banner__message">{message}</p>
      {requestId ? (
        <p className="error-banner__reference">Reference ID: <code>{requestId}</code></p>
      ) : null}
      <button type="button" className="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}
