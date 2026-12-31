/**
 * Route guard for client auth (c-deliverable).
 *
 * On first mount it probes `/api/auth/me` to decide whether client auth is
 * active. If the probe succeeds, the user is authenticated and proceeds.
 * If it fails with 401, the login page shows. If the server returns a
 * non-401 error (e.g. the route doesn't exist because client auth is off),
 * the guard passes through — the app falls back to Basic auth as before.
 *
 * A network error shows a retryable error state when a session exists,
 * rather than silently disabling auth (which would leak cached data).
 */
import { useEffect, useState } from "react";
import { Button, Result, Skeleton } from "antd";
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
    const [error, setError] = useState<string | null>(null);
    const [retryCount, setRetryCount] = useState(0);

    useEffect(() => {
        if (checked) return;
        let cancelled = false;
        (async () => {
            try {
                const cfgRes = await fetch("/api/auth/config");
                if (cfgRes.ok) {
                    const cfg = (await cfgRes.json()) as {
                        has_demo_project?: boolean;
                    };
                    if (cfg.has_demo_project && !cancelled) {
                        setDemoProjectId("__server__");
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
                    if (res.status === 401) {
                        logout();
                    } else if (!cancelled) {
                        setError("Server error. Try again in a moment.");
                        setProbing(false);
                        return;
                    }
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
                // Non-401 (e.g. 404): client auth is not active.
                if (!cancelled) {
                    setChecked(false);
                    setProbing(false);
                }
            } catch {
                if (!cancelled) {
                    if (token) {
                        setError(
                            "Could not reach the server. Check your connection and try again.",
                        );
                    } else {
                        setChecked(false);
                    }
                    setProbing(false);
                }
            }
        })();
        return () => {
            cancelled = true;
        };
    }, [checked, token, logout, setChecked, setDemoProjectId, retryCount]);

    if (probing) return <Skeleton active paragraph={{ rows: 4 }} style={{ padding: 40 }} />;

    if (error)
        return (
            <Result
                status="error"
                title="Connection failed"
                subTitle={error}
                extra={
                    <Button
                        type="primary"
                        onClick={() => {
                            setError(null);
                            setProbing(true);
                            useAuthStore.setState({ checked: false });
                            setRetryCount((c) => c + 1);
                        }}
                    >
                        Retry
                    </Button>
                }
            />
        );

    if (authEnabled && !token) return <LoginPage />;

    return <>{children}</>;
}
