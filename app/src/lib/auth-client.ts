'use client';

import { createAuthClient } from 'better-auth/react';

/**
 * Client-side Better Auth client.
 * Same-origin deployments need no baseURL - it uses the current origin.
 */
export const authClient = createAuthClient();

export const { signIn, signUp, signOut, useSession } = authClient;
