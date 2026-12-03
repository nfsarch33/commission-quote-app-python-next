import { cleanup, render, screen } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { QuoteForm } from "./QuoteForm";

afterEach(cleanup);

async function fillValidForm(user: UserEvent) {
  await user.type(screen.getByLabelText("Loan amount (AUD)"), "2500.50");
  await user.type(screen.getByLabelText("Loan term (months)"), "60");
  await user.selectOptions(screen.getByLabelText("Risk band"), "HIGH");
}

describe("QuoteForm", () => {
  it("associates labels with their fields", () => {
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    expect(screen.getByLabelText("Loan amount (AUD)")).toBeInTheDocument();
    expect(screen.getByLabelText("Loan term (months)")).toBeInTheDocument();
    expect(screen.getByLabelText("Risk band")).toBeInTheDocument();
  });

  it("uses the right keyboards for numeric entry", () => {
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    expect(screen.getByLabelText("Loan amount (AUD)")).toHaveAttribute("inputMode", "decimal");
    expect(screen.getByLabelText("Loan term (months)")).toHaveAttribute("inputMode", "numeric");
  });

  it("shows the field error after a blur with an empty amount", async () => {
    const user = userEvent.setup();
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    const amount = screen.getByLabelText("Loan amount (AUD)");
    await user.click(amount);
    await user.tab();

    expect(screen.getByText("Enter a loan amount.")).toBeInTheDocument();
    expect(amount).toHaveAttribute("aria-invalid", "true");
    expect(amount).toHaveAttribute("aria-describedby", "loanAmount-error");
  });

  it("shows the digits-only message for smuggled formats", async () => {
    const user = userEvent.setup();
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    const amount = screen.getByLabelText("Loan amount (AUD)");
    await user.type(amount, "1e3");
    await user.tab();

    expect(
      screen.getByText("Use digits only, with at most a decimal point (for example 250000 or 2500.50)."),
    ).toBeInTheDocument();
  });

  it("clears a field error while it is being fixed", async () => {
    const user = userEvent.setup();
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    const amount = screen.getByLabelText("Loan amount (AUD)");
    await user.type(amount, "1e3");
    await user.tab();
    expect(
      screen.getByText("Use digits only, with at most a decimal point (for example 250000 or 2500.50)."),
    ).toBeInTheDocument();

    await user.clear(amount);
    await user.type(amount, "5000");

    expect(
      screen.queryByText("Use digits only, with at most a decimal point (for example 250000 or 2500.50)."),
    ).not.toBeInTheDocument();
    expect(amount).not.toHaveAttribute("aria-invalid");
  });

  it("does not submit when validation fails and focuses the first invalid field", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    render(<QuoteForm onSubmit={onSubmit} submitting={false} />);

    await user.click(screen.getByRole("button", { name: "Get quote" }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByText("Enter a loan amount.")).toBeInTheDocument();
    expect(screen.getByText("Enter a loan term.")).toBeInTheDocument();
    expect(screen.getByText("Select a risk band.")).toBeInTheDocument();
    expect(screen.getByLabelText("Loan amount (AUD)")).toHaveFocus();
  });

  it("shows no errors when blurring a fully valid form", async () => {
    const user = userEvent.setup();
    render(<QuoteForm onSubmit={() => {}} submitting={false} />);

    await fillValidForm(user);
    await user.tab();

    expect(document.querySelector(".field__error")).toBeNull();
    expect(screen.queryByRole("button", { name: "Get quote" })).toBeEnabled();
  });

  it("submits the typed request and disables the button while loading", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    const { rerender } = render(<QuoteForm onSubmit={onSubmit} submitting={false} />);

    await fillValidForm(user);
    await user.click(screen.getByRole("button", { name: "Get quote" }));

    expect(onSubmit).toHaveBeenCalledOnce();
    expect(onSubmit).toHaveBeenCalledWith({
      loanAmount: 2500.5,
      loanTermInMonths: 60,
      riskBand: "HIGH",
    });

    rerender(<QuoteForm onSubmit={onSubmit} submitting={true} />);
    expect(screen.getByRole("button", { name: "Get quote" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Get quote" })).toHaveAttribute("aria-busy", "true");
  });
});
