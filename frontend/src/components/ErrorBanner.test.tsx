import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorBanner } from "./ErrorBanner";

afterEach(cleanup);

describe("ErrorBanner", () => {
  it("announces the message as an alert", () => {
    render(<ErrorBanner message="The quote service is temporarily unavailable." onRetry={() => {}} />);

    expect(screen.getByRole("alert")).toHaveTextContent(
      "The quote service is temporarily unavailable.",
    );
  });

  it("shows the reference id when one exists", () => {
    render(
      <ErrorBanner message="Busy." requestId="req-abc" onRetry={() => {}} />,
    );

    expect(screen.getByText("Reference ID:")).toBeInTheDocument();
    expect(screen.getByText("req-abc")).toBeInTheDocument();
  });

  it("hides the reference line when there is no request id", () => {
    render(<ErrorBanner message="Busy." onRetry={() => {}} />);

    expect(screen.queryByText("Reference ID:")).not.toBeInTheDocument();
  });

  it("retries through the callback", async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();
    render(<ErrorBanner message="Busy." onRetry={onRetry} />);

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(onRetry).toHaveBeenCalledOnce();
  });
});
