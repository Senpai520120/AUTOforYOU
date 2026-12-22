/**
 * Waits that have a reason, in one place. Everything else uses the Playwright defaults.
 */

/** Pages cache the site settings and content for up to 60 s: reload until the change shows up. For `expect(...).toPass`. */
export const PAGE_CACHE = { timeout: 90_000, intervals: [5_000] };

/** One look at a reloaded page inside `toPass(PAGE_CACHE)`: short, because the loop repeats it. */
export const ONE_LOOK = { timeout: 2_000 };

/** One attempt inside `toPass` while the page hydrates and may drop the first click or the typed value. */
export const HYDRATION = { timeout: 500 };
