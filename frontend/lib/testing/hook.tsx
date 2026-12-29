import { act, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** Runs a hook inside a real component. `current()` is its latest result, `seen` all of them. */
export async function renderHook<P, R>(hook: (props: P) => R, props: P, wrap: (children: ReactNode) => ReactNode = (c) => c) {
  const seen: R[] = [];
  function Probe({ value }: { value: P }) {
    seen.push(hook(value));
    return null;
  }
  const root = createRoot(document.createElement('div'));
  const render = (value: P) => act(async () => { root.render(wrap(<Probe value={value} />)); });
  await render(props);
  return { seen, current: () => seen.at(-1)!, render, unmount: () => act(async () => { root.unmount(); }) };
}

export { act };
