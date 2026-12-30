/**
 * Route guard for client auth (c-deliverable).
 *
 * On first mount it probes `/api/auth/me` to decide whether client auth is
 * active. If the probe succeeds, the user is authenticated and proceeds.
 * If it fails with 401, the login page shows. If the server returns a
 * non-401 error (e.g. the route doesn't exist because client auth is off),
 * the guard passes through — the app falls back to Basic auth as before.
 */
import { useEffect, useState } from "react";
import { Skeleton } from "antd";
import { useAuthStore } from "@/store/auth";
import { LoginPage } from "@/pages/LoginPage";

export function AuthGate({ children }: { children: React.ReactNode }) {
    const token = useAuthStore((s) => s.token);
    const checked = useAuthStore((s) => s.checked);
    const authEnabled = useAuthStore((s) => s.authEnabled);
    const setChecked = useAuthStore((s) => s.setChecked);
    const logout = useAuthStore((s) => s.logout);
    const [probing, setProbing] = useState(!checked);

    useEffect(() => {
        if (checked) return;
        let cancelled = false;
        (async () => {
            try {
                if (token) {
                    // Validate the stored token.
                    const res = await fetch("/api/auth/me", {
                        headers: { Authorization: `Bearer ${token}` },
                    });
                    if (res.ok) {
                        // Token still valid — mark as checked and continue.
                        if (!cancelled) {
                            setChecked(true);
                            setProbing(false);
                        }
                        return;
                    }
                    // Token expired or invalid.
                    logout();
                }
                // No token — check if client auth is even active by probing /api/auth/me
                // without credentials. 401 = auth is active. 404 or other = auth not active.
                const probe = await fetch("/api/auth/me");
                if (probe.status === 401) {
                    if (!cancelled) {
                        setChecked(true);
                        setProbing(false);
                    }
                    return;
                }
                // Client auth routes don't exist — auth not enabled.
                if (!cancelled) {
                    setChecked(false);
                    setProbing(false);
                }
            } catch {
                // Network error — pass through so Basic auth dialog can show.
                if (!cancelled) {
                    setChecked(false);
                    setProbing(false);
                }
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [checked, token, logout, setChecked]);

    if (probing) return <Skeleton active paragraph={{ rows: 4 }} style={{ padding: 40 }} />;

    // Client auth is active but no valid token — show login.
    if (authEnabled && !token) return <LoginPage />;

    // Either auth is not enabled (Basic auth mode) or we have a valid token.
    return <>{children}</>;
}
