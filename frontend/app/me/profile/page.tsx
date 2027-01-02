import { getSiteSections } from '@/lib/sections.server';
import ProfileScreen from './ProfileScreen';

export default async function ProfilePage() {
  return <ProfileScreen sections={await getSiteSections()} />;
}
