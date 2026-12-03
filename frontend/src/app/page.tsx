import { ErrorBoundary } from "@/components/ErrorBoundary";
import { QuoteWorkbench } from "@/components/QuoteWorkbench";

export default function HomePage() {
  return (
    <main id="main-content" className="page">
      <header className="page__header">
        <h1>Commission quote tool</h1>
        <p className="page__intro">
          Enter the loan details to get an indicative commission quote.
        </p>
      </header>
      <ErrorBoundary>
        <QuoteWorkbench />
      </ErrorBoundary>
    </main>
  );
}
