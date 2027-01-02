import { expect, type Locator, type Page } from '@playwright/test';
import { HYDRATION } from '../helpers/timeouts';

/** The site header: a component object, because it is on every page. */
export class Header {
  readonly root: Locator;
  readonly loginLink: Locator;
  /** The signed-in user's menu (desktop): its presence means "signed in". */
  readonly accountButton: Locator;
  private readonly panelButton: Locator;
  readonly accountMenu: Locator;
  readonly burger: Locator;
  readonly mobileMenu: Locator;

  constructor(private readonly page: Page) {
    this.root = page.getByRole('banner');
    this.loginLink = this.root.getByRole('link', { name: 'Увійти' });
    this.panelButton = this.root.getByRole('button', { name: 'Кабінет' });
    // On the pages of the cabinet the panel is beside the page, and the avatar is a link.
    this.accountButton = this.panelButton.or(this.root.getByRole('link', { name: 'Мій кабінет' }));
    this.accountMenu = page.getByTestId('side-nav');
    // includeHidden: the open sheet is modal and hides the rest of the page from the accessibility tree.
    // Anchored: the side panel of the cabinet has «Згорнути меню».
    this.burger = page.getByRole('button', { name: /^Меню/, includeHidden: true });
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

  async openAccountMenu(): Promise<Locator> {
    await expect(async () => {
      if (!(await this.accountMenu.isVisible())) await this.panelButton.click(HYDRATION);
      await expect(this.accountMenu).toBeVisible(HYDRATION);
    }).toPass();
    return this.accountMenu;
  }

  async logout(options?: { noWaitAfter?: boolean }): Promise<void> {
    const menu = await this.openAccountMenu();
    await menu.getByRole('button', { name: 'Вийти' }).click(options);
  }
}
