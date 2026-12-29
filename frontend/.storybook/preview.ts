import type { Preview } from '@storybook/nextjs-vite';
// Design system tokens (11.13) and Tailwind: the same file as in the app.
import '../app/globals.css';
import { installFakeFetch } from '../stories/fixtures/site';

// No requests to the API: fetch is replaced before the first render (forms and AuthProvider call the API from
// effects).
installFakeFetch();

// Font: next/font/google (Manrope) would require the network during Storybook build, so it is not used here.
// --font-sans in globals.css falls back to ui-sans-serif/system-ui. Text metrics differ a bit from the site.

const preview: Preview = {
  parameters: {
    layout: 'centered',
    controls: { matchers: { color: /(background|color)$/i, date: /Date$/i } },
    // a11y: violations make the Storybook test run red (they are not silently ignored).
    a11y: { test: 'error' },
    nextjs: { appDirectory: true },
  },
};

export default preview;
