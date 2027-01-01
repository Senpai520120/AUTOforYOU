import { EmailChangeLink } from '../EmailChangeLink';

export default function EmailChangeConfirmPage() {
  return (
    <EmailChangeLink action="confirm" title="Підтвердження email"
      text="Цю адресу буде прив’язано до акаунту AUTOforYOU: вхід буде за нею, а інші пристрої вийдуть. Якщо ви не створювали акаунт на AUTOforYOU або не просили додати цю адресу, не підтверджуйте. Якщо ви повертаєтеся на попередню адресу, старий пароль перестане діяти."
      button="Підтвердити email" done="Email підтверджено." />
  );
}
