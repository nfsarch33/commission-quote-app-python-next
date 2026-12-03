import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import HomePage from "./page";

afterEach(cleanup);

describe("HomePage", () => {
  it("renders the heading and the quote form", () => {
    render(<HomePage />);

    expect(screen.getByRole("heading", { level: 1, name: "Commission quote tool" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Get quote" })).toBeInTheDocument();
    expect(screen.getByLabelText("Loan amount (AUD)")).toBeInTheDocument();
  });
});
