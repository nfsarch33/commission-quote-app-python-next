import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorBoundary } from "./ErrorBoundary";

function Bomb({ mode }: { mode: "ok" | "boom" }): React.JSX.Element {
  if (mode === "boom") {
    throw new Error("render explosion");
  }
  return <p>all good</p>;
}

function renderBoundary(initialMode: "ok" | "boom") {
  return render(
    <ErrorBoundary>
      <Bomb mode={initialMode} />
    </ErrorBoundary>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ErrorBoundary", () => {
  it("renders children when nothing throws", () => {
    renderBoundary("ok");

    expect(screen.getByText("all good")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a readable fallback when a child throws", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    renderBoundary("boom");

    expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
    expect(screen.queryByText("all good")).not.toBeInTheDocument();
  });

  it("resets so children render again", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const user = userEvent.setup();
    const view = renderBoundary("boom");

    // The child is fixed while the fallback is showing; the boundary
    // still holds the error until it is reset.
    view.rerender(
      <ErrorBoundary>
        <Bomb mode="ok" />
      </ErrorBoundary>,
    );
    expect(screen.queryByText("all good")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(screen.getByText("all good")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("reloads the page from the fallback", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    const reload = vi.fn();
    vi.stubGlobal("location", { reload });
    const user = userEvent.setup();
    renderBoundary("boom");

    await user.click(screen.getByRole("button", { name: "Reload page" }));

    expect(reload).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });
});
