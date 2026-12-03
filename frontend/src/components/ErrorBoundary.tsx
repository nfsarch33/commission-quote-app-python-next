"use client";

import { Component, type ReactNode } from "react";

type ErrorBoundaryProps = {
  children: ReactNode;
};

type ErrorBoundaryState = {
  error: Error | undefined;
};

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: undefined };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error): void {
    console.error("Unexpected render error", error);
  }

  private reset = (): void => {
    this.setState({ error: undefined });
  };

  private reload = (): void => {
    window.location.reload();
  };

  render(): ReactNode {
    const { error } = this.state;
    if (error === undefined) {
      return this.props.children;
    }
    return (
      <section role="alert" className="error-page">
        <h2>Something went wrong</h2>
        <p>An unexpected error occurred. Try again, or reload the page.</p>
        <div className="error-page__actions">
          <button type="button" className="button" onClick={this.reset}>
            Try again
          </button>
          <button type="button" className="button button--secondary" onClick={this.reload}>
            Reload page
          </button>
        </div>
      </section>
    );
  }
}
