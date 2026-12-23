import { EmailChangeLink } from '../EmailChangeLink';

export default function EmailChangeCancelPage() {
  return (
    <EmailChangeLink action="cancel" title="Скасування зміни email"
      text="Email акаунту залишиться без змін. Якщо запит робили не ви, після цього змініть пароль."
      button="Скасувати зміну" done="Запит скасовано. Email не змінився." />
  );
}
