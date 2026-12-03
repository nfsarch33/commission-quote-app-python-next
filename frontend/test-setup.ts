import "@testing-library/jest-dom/vitest";

// jsdom does not implement AbortSignal.timeout; the API client and proxy
// rely on it, so polyfill it here when missing.
if (typeof AbortSignal.timeout !== "function") {
  AbortSignal.timeout = (delayMs: number) => {
    const controller = new AbortController();
    setTimeout(() => {
      controller.abort(new DOMException("The operation timed out.", "TimeoutError"));
    }, delayMs);
    return controller.signal;
  };
}
