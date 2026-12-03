import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Commission quote tool",
  description: "Calculate an indicative commission quote for a loan.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-AU">
      <body>
        <div className="app-shell">
          <a href="#main-content" className="skip-link">
            Skip to content
          </a>
          {children}
        </div>
      </body>
    </html>
  );
}
