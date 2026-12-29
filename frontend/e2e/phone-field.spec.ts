import { test, expect } from './fixtures';

/** Phone field: country code from a list, spaces put by the site, the answer before the form is sent. */
test.describe('Phone field', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/register');
    // The streamed form is first in the page hidden: pressSequentially does not wait and would type into nothing.
    await expect(page.getByLabel('Телефон')).toBeVisible();
  });

  test('the country code is visible, spaces are set by the site, a valid number is confirmed before sending', async ({ page }) => {
    const phone = page.getByLabel('Телефон');
    await expect(page.getByTestId('phone-code')).toHaveText('UA+380');
    await phone.pressSequentially('0671234567');
    await expect(phone).toHaveValue('67 123 45 67');
    await expect(page.getByText('Номер підходить')).toBeVisible();
    await expect(phone).toHaveAttribute('autocomplete', 'tel');
  });

  test('the error says what exactly is wrong and disappears as soon as the number is fixed', async ({ page }) => {
    const phone = page.getByLabel('Телефон');
    const error = page.getByTestId('phone-error');
    await phone.pressSequentially('67 123 45');
    // While the number is being typed the field does not complain.
    await expect(phone).toHaveValue('67 123 45');
    await expect(error).toHaveCount(0);
    await phone.blur();
    await expect(error).toHaveText('Додайте ще 2 цифри.');
    await expect(phone).toHaveAttribute('aria-invalid', 'true');

    await phone.press('End');
    await phone.pressSequentially('67');
    await expect(error).toHaveCount(0);
    await expect(page.getByText('Номер підходить')).toBeVisible();
    await phone.pressSequentially('8');
    await expect(error).toHaveText('Приберіть зайве: 1 цифру.');
  });

  for (const typed of ['0048512345678', '+48512345678']) {
    test(`номер з кодом можна набрати вручну: ${typed}`, async ({ page }) => {
      const phone = page.getByLabel('Телефон');
      await phone.pressSequentially(typed);
      await expect(phone).toHaveValue('512 345 678');
      await expect(page.getByTestId('phone-code')).toHaveText('PL+48');
      await expect(phone).toHaveAccessibleDescription(/Код країни \+48/);
    });
  }

  test('the country can be chosen from the list or the number with the code pasted; Russia is not in the list', async ({ page }) => {
    const phone = page.getByLabel('Телефон');
    const country = page.getByRole('combobox', { name: 'Код країни' });
    await phone.fill('+48512345678');
    await expect(country).toHaveValue('PL');
    await expect(phone).toHaveValue('512 345 678');

    await country.selectOption({ label: 'Німеччина (+49)' });
    await expect(page.getByTestId('phone-code')).toHaveText('DE+49');
    await phone.fill('0151 23456789');
    await expect(phone).toHaveValue('151 2345 6789');

    const names = await country.getByRole('option').allTextContents();
    expect(names).toContain('Україна (+380)');
    expect(names.filter((name) => name.includes('(+7)'))).toEqual([]);
    await phone.fill('+7 916 123 45 67');
    await phone.blur();
    await expect(page.getByTestId('phone-error')).toHaveText('Оберіть код країни зі списку зліва.');
  });

  test('an edit in the middle of the number: the cursor stays in place', async ({ page }) => {
    const phone = page.getByLabel('Телефон');
    await phone.fill('671234567');
    await phone.press('Home');
    for (let i = 0; i < 3; i += 1) await phone.press('ArrowRight'); // «67 |123 45 67»
    await phone.press('Backspace'); // the space
    await phone.press('Backspace'); // «7»
    await phone.pressSequentially('3');
    await expect(phone).toHaveValue('63 123 45 67');
    await phone.press('Delete'); // the space
    await phone.press('Delete'); // «1»
    await phone.pressSequentially('9');
    await expect(phone).toHaveValue('63 923 45 67');
  });
});
