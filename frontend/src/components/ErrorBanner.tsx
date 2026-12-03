"use client";

export type ErrorBannerProps = {
  message: string;
  requestId?: string;
  onRetry: () => void;
};

export function ErrorBanner(_props: ErrorBannerProps) {
  return <div role="alert" />;
}
