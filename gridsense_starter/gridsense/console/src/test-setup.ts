// TEMPORARY - owned by Platform (Member A), replace with the real shell.
import "@testing-library/jest-dom/vitest";

class TestResizeObserver implements ResizeObserver {
  constructor(_callback: ResizeObserverCallback) {}
  observe(_target: Element, _options?: ResizeObserverOptions): void {}
  unobserve(_target: Element): void {}
  disconnect(): void {}
}

globalThis.ResizeObserver = TestResizeObserver;
