/** Vehicle systems as NHTSA names them: the part of `component` before the first colon. */
const SYSTEMS: Record<string, string> = {
  'AIR BAGS': 'Подушки безпеки',
  'BACK OVER PREVENTION': 'Камера й датчики заднього ходу',
  'CHILD SEAT': 'Дитяче крісло',
  'ELECTRICAL SYSTEM': 'Електрика',
  'ELECTRONIC STABILITY CONTROL': 'Система стабілізації (ESP)',
  'ENGINE': 'Двигун',
  'ENGINE AND ENGINE COOLING': 'Двигун та охолодження',
  'EQUIPMENT': 'Обладнання',
  'EXTERIOR LIGHTING': 'Зовнішнє освітлення',
  'FORWARD COLLISION AVOIDANCE': 'Запобігання зіткненню',
  'FUEL SYSTEM, DIESEL': 'Паливна система (дизель)',
  'FUEL SYSTEM, GASOLINE': 'Паливна система (бензин)',
  'FUEL SYSTEM, OTHER': 'Паливна система',
  'HYBRID PROPULSION SYSTEM': 'Гібридна силова установка',
  'INTERIOR LIGHTING': 'Освітлення салону',
  'LANE DEPARTURE': 'Утримання в смузі',
  'LATCHES/LOCKS/LINKAGES': 'Замки та механізми дверей',
  'PARKING BRAKE': 'Стоянкове гальмо',
  'POWER TRAIN': 'Трансмісія',
  'SEAT BELTS': 'Паски безпеки',
  'SEATS': 'Сидіння',
  'SERVICE BRAKES': 'Гальма',
  'SERVICE BRAKES, AIR': 'Гальма',
  'SERVICE BRAKES, ELECTRIC': 'Гальма',
  'SERVICE BRAKES, HYDRAULIC': 'Гальма',
  'STEERING': 'Кермове керування',
  'STRUCTURE': 'Кузов',
  'SUSPENSION': 'Підвіска',
  'TIRES': 'Шини',
  'TRACTION CONTROL SYSTEM': 'Протибуксувальна система',
  'TRAILER HITCHES': 'Причіпний пристрій',
  'VEHICLE SPEED CONTROL': 'Керування швидкістю',
  'VISIBILITY': 'Скло, дзеркала, склоочисники',
  'VISIBILITY/WIPER': 'Скло, дзеркала, склоочисники',
  'WHEELS': 'Колеса',
};

/** The system in Ukrainian; a name that is not in the list stays as NHTSA wrote it. */
export function recallSystem(component: string): string {
  const system = component.split(':')[0].trim();
  if (!system || system === 'UNKNOWN OR OTHER') return 'Без вказаного вузла';
  return SYSTEMS[system] ?? system;
}
