import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import RootLayout from "./layout";

describe("RootLayout", () => {
  it("declares Australian English, a skip link and renders children", () => {
    const markup = renderToStaticMarkup(
      <RootLayout>
        <p>page content</p>
      </RootLayout>,
    );

    expect(markup.startsWith('<html lang="en-AU">')).toBe(true);
    expect(markup).toContain(">Skip to content<");
    expect(markup).toContain("page content");
    expect(markup.endsWith("</html>")).toBe(true);
  });
});
