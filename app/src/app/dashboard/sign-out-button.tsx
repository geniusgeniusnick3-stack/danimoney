'use client';

import { useRouter } from 'next/navigation';
import { authClient } from '@/lib/auth-client';

export default function SignOutButton() {
  const router = useRouter();
  return (
    <button
      type="button"
      className="ghost"
      onClick={async () => {
        await authClient.signOut();
        router.push('/signin');
        router.refresh();
      }}
    >
      Sign out
    </button>
  );
}
