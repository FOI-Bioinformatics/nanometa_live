import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Mantine reads matchMedia and ResizeObserver, which jsdom does not provide.
Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }),
})

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = ResizeObserverStub

// jsdom does not lay out: Mantine's combobox scrolls the selected option into
// view and the router scrolls the window on navigation.
Element.prototype.scrollIntoView = function scrollIntoView() {}
window.scrollTo = (() => {}) as typeof window.scrollTo

afterEach(() => cleanup())
