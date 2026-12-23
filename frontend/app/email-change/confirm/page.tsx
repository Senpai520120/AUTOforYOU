import { EmailChangeLink } from '../EmailChangeLink';

export default function EmailChangeConfirmPage() {
  return (
    <EmailChangeLink action="confirm" title="Новий email"
      text="Цю адресу буде прив’язано до акаунту AUTOforYOU: вхід буде за нею, а інші пристрої вийдуть. Підтверджуйте, лише якщо ви самі про це просили. Якщо ви повертаєтеся на попередню адресу, старий пароль перестане діяти."
      button="Підтвердити email" done="Email змінено." />
  );
}
