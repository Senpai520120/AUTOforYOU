import { EmailChangeLink } from '../EmailChangeLink';

export default function EmailChangeUndoPage() {
  return (
    <EmailChangeLink action="undo" title="Повернення акаунту"
      text="Email акаунту знову стане попереднім, усі пристрої вийдуть, а старий пароль перестане діяти: після цього задайте новий. Telegram буде відв’язано разом із підтвердженням телефону, їх можна підключити знову."
      button="Повернути email" done="Email повернуто. Старий пароль більше не діє." />
  );
}
