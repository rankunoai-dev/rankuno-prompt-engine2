/**
 * Client auth state (Zustand, persisted to localStorage).
 *
 * When client auth is active the app stores a Bearer token and the user
 * profile returned by `/api/auth/login`. The token is injected into every
 * fetch by `client.ts`. When client auth is *not* active (the app is behind
 * Basic auth only) the store stays empty and the app behaves as before.
 */
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ClientRole = "client" | "analyst";

export interface AuthUser {
    id: string;
    username: string;
    display_name: string;
    role: ClientRole;
    project_ids: string[];
}

interface AuthState {
    token: string | null;
    user: AuthUser | null;
    expiresAt: string | null;
    /** True once the app has checked whether client auth is active. */
    checked: boolean;
    /** True when the server has client auth enabled (users exist). */
    authEnabled: boolean;

    login: (token: string, user: AuthUser, expiresAt: string) => void;
    logout: () => void;
    setChecked: (enabled: boolean) => void;
}

export const useAuthStore = create<AuthState>()(
    persist(
        (set) => ({
            token: null,
            user: null,
            expiresAt: null,
            checked: false,
            authEnabled: false,

            login: (token, user, expiresAt) =>
                set({ token, user, expiresAt, checked: true, authEnabled: true }),
            logout: () => set({ token: null, user: null, expiresAt: null }),
            setChecked: (authEnabled) => set({ checked: true, authEnabled }),
        }),
        {
            name: "prompt-engine-auth",
            partialize: (s) => ({
                token: s.token,
                user: s.user,
                expiresAt: s.expiresAt,
                authEnabled: s.authEnabled,
            }),
        },
    ),
);
