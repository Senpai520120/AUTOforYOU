/** The password `e2e_seed` gave to every seeded account. */
export function e2ePassword(): string {
  const password = process.env.E2E_PASSWORD;
  if (!password) throw new Error('E2E_PASSWORD не задано: потрібен той самий пароль, з яким виконано e2e_seed.');
  return password;
}
