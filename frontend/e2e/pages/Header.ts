import { expect, type Locator, type Page } from '@playwright/test';
import { HYDRATION } from '../helpers/timeouts';

/** The site header: a component object, because it is on every page. */
export class Header {
  readonly root: Locator;
  readonly loginLink: Locator;
  readonly logoutButton: Locator;
  readonly burger: Locator;
  readonly mobileMenu: Locator;

  constructor(page: Page) {
    this.root = page.getByRole('banner');
    this.loginLink = this.root.getByRole('link', { name: 'Увійти' });
    this.logoutButton = this.root.getByRole('button', { name: 'Вийти' });
    this.burger = page.getByRole('button', { name: 'Меню' });
    this.mobileMenu = page.getByRole('navigation', { name: 'Мобільне меню' });
  }

  /** Hydration can swallow the first click, so it repeats until the menu is open. */
  async openMenu(): Promise<Locator> {
    await expect(async () => {
      if ((await this.burger.getAttribute('aria-expanded')) !== 'true') await this.burger.click();
      await expect(this.burger).toHaveAttribute('aria-expanded', 'true', HYDRATION);
    }).toPass();
    return this.mobileMenu;
  }
}
