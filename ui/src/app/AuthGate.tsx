/**
 * Route guard for client auth (c-deliverable).
 *
 * On first mount it probes `/api/auth/me` to decide whether client auth is
 * active. If the probe succeeds, the user is authenticated and proceeds.
 * If it fails with 401, the login page shows. If the server returns a
 * non-401 error (e.g. the route doesn't exist because client auth is off),
 * the guard passes through — the app falls back to Basic auth as before.
 *
 * Also fetches `/api/auth/config` to learn the demo project ID.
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
    const setDemoProjectId = useAuthStore((s) => s.setDemoProjectId);
    const logout = useAuthStore((s) => s.logout);
    const [probing, setProbing] = useState(!checked);

    useEffect(() => {
        if (checked) return;
        let cancelled = false;
        (async () => {
            try {
                // Fetch config (public endpoint) to get demo project ID.
                const cfgRes = await fetch("/api/auth/config");
                if (cfgRes.ok) {
                    const cfg = (await cfgRes.json()) as {
                        demo_project_id?: string | null;
                    };
                    if (cfg.demo_project_id && !cancelled) {
                        setDemoProjectId(cfg.demo_project_id);
                    }
                }

                if (token) {
                    const res = await fetch("/api/auth/me", {
                        headers: { Authorization: `Bearer ${token}` },
                    });
                    if (res.ok) {
                        if (!cancelled) {
                            setChecked(true);
                            setProbing(false);
                        }
                        return;
                    }
                    logout();
                }
                // No token — check if client auth is active.
                const probe = await fetch("/api/auth/me");
                if (probe.status === 401) {
                    if (!cancelled) {
                        setChecked(true);
                        setProbing(false);
                    }
                    return;
                }
                if (!cancelled) {
                    setChecked(false);
                    setProbing(false);
                }
            } catch {
                if (!cancelled) {
                    setChecked(false);
                    setProbing(false);
                }
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [checked, token, logout, setChecked, setDemoProjectId]);

    if (probing) return <Skeleton active paragraph={{ rows: 4 }} style={{ padding: 40 }} />;

    if (authEnabled && !token) return <LoginPage />;

    return <>{children}</>;
}
