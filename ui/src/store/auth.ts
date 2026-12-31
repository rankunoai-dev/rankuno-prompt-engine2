/**
 * Client auth state (Zustand, persisted to sessionStorage).
 *
 * When client auth is active the app stores a Bearer token and the user
 * profile returned by `/api/auth/login`. The token is injected into every
 * fetch by `client.ts`. When client auth is *not* active (the app is behind
 * Basic auth only) the store stays empty and the app behaves as before.
 *
 * The `uiMode` controls which interface the user sees:
 * - `c-deliverable`: simple client screens (their projects only)
 * - `beta-v`: full analyst UI (all projects for master/analyst)
 */
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

export type ClientRole = "client" | "analyst" | "master";
export type UiMode = "c-deliverable" | "beta-v";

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
    /** The demo project shown to clients in beta-v mode. */
    demoProjectId: string | null;
    /** Which UI the user is viewing. */
    uiMode: UiMode;

    login: (token: string, user: AuthUser, expiresAt: string) => void;
    logout: () => void;
    setChecked: (enabled: boolean) => void;
    setDemoProjectId: (id: string | null) => void;
    setUiMode: (mode: UiMode) => void;
}

let _onIdentityChange: (() => void) | null = null;

/** Register a callback fired on login and logout to clear external caches. */
export function setIdentityChangeCallback(cb: () => void): void {
    _onIdentityChange = cb;
}

export const useAuthStore = create<AuthState>()(
    persist(
        (set, get) => ({
            token: null,
            user: null,
            expiresAt: null,
            checked: false,
            authEnabled: false,
            demoProjectId: null,
            uiMode: "c-deliverable",

            login: (token, user, expiresAt) => {
                _onIdentityChange?.();
                set({
                    token,
                    user,
                    expiresAt,
                    checked: true,
                    authEnabled: true,
                    uiMode: user.role === "client" ? "c-deliverable" : get().uiMode,
                });
            },
            logout: () => {
                _onIdentityChange?.();
                set({ token: null, user: null, expiresAt: null });
            },
            setChecked: (authEnabled) => set({ checked: true, authEnabled }),
            setDemoProjectId: (demoProjectId) => set({ demoProjectId }),
            setUiMode: (uiMode) => set({ uiMode }),
        }),
        {
            name: "prompt-engine-auth",
            storage: createJSONStorage(() => sessionStorage),
            partialize: (s) => ({
                token: s.token,
                user: s.user,
                expiresAt: s.expiresAt,
                authEnabled: s.authEnabled,
                uiMode: s.uiMode,
            }),
        },
    ),
);

/** True when the current user is master or analyst (team). */
export function isMasterOrAnalyst(): boolean {
    const role = useAuthStore.getState().user?.role;
    return role === "master" || role === "analyst";
}
