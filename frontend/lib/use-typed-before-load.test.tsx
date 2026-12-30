import { act, createRef } from 'react';
import { createRoot } from 'react-dom/client';
import { describe, expect, it, vi } from 'vitest';
import { useFieldTypedBeforeLoad, useTypedBeforeLoad } from './use-typed-before-load';
import { renderHook } from './testing/hook';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function mount(html: string) {
  const form = document.createElement('form');
  form.innerHTML = html;
  const ref = createRef<HTMLFormElement>() as { current: HTMLFormElement };
  ref.current = form;
  const take = vi.fn();
  function Probe() {
    useTypedBeforeLoad(ref, take);
    return null;
  }
  const root = createRoot(document.createElement('div'));
  await act(async () => root.render(<Probe />));
  await act(async () => root.render(<Probe />));
  return take;
}

describe('useTypedBeforeLoad', () => {
  it('takes the typed text once, without empty fields and checkboxes', async () => {
    const take = await mount('<input name="email" value="a@b.test"><input name="password"><input type="checkbox" name="ok" checked>');
    expect(take.mock.calls).toEqual([[{ email: 'a@b.test' }]]);
  });

  it('says nothing when nothing was typed', async () => {
    expect(await mount('<input name="email">')).not.toHaveBeenCalled();
  });
});

describe('useFieldTypedBeforeLoad', () => {
  it.each([
    ['67 123', [['67 123']]],
    ['+380', []],
    ['', []],
  ])('a field with «%s» rendered as «+380»', async (value, calls) => {
    const field = document.createElement('input');
    field.value = value;
    const take = vi.fn();
    const { render } = await renderHook(() => useFieldTypedBeforeLoad({ current: field }, '+380', take), null);
    await render(null);
    expect(take.mock.calls).toEqual(calls);
  });
});
