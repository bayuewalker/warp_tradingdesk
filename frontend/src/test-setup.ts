import "@testing-library/jest-dom/vitest";

// jsdom has no canvas: renderers bail out on a null context.
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as HTMLCanvasElement["getContext"];
window.scrollTo = (() => undefined) as typeof window.scrollTo;
