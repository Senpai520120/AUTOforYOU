/** Makes offered as chips on the home page, most wanted first; only those the catalogue API returns are shown. */
export const POPULAR_MAKES = [
  'Volkswagen', 'Toyota', 'BMW', 'Audi', 'Skoda', 'Renault', 'Mercedes-Benz', 'Nissan',
  'Hyundai', 'Ford', 'Mazda', 'Kia', 'Honda', 'Chevrolet', 'Opel', 'Peugeot',
  'Mitsubishi', 'Lexus', 'Tesla', 'Subaru', 'Volvo', 'Jeep', 'Daewoo', 'ЗАЗ',
] as const;

/** Chips shown before «Показати ще». */
export const POPULAR_MAKES_FIRST = 8;
