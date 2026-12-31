/**
 * Route guard for client auth (c-deliverable).
 *
 * On first mount it probes `/api/auth/me` to decide whether client auth is
 * active. If the probe succeeds, the user is authenticated and proceeds.
 * If it fails with 401, the login page shows. If the server returns 404
 * (the route doesn't exist because client auth is off), the guard passes
 * through — the app falls back to Basic auth as before.
 *
 * Any other error (502/503, network failure) shows a retryable error state
 * rather than silently disabling auth (which would persist authEnabled=false
 * to sessionStorage and leave the user stuck).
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
                if (token) {
                    const res = await fetch("/api/auth/me", {
                        headers: { Authorization: `Bearer ${token}` },
                    });
                    if (res.ok) {
                        if (!cancelled) {
                            const data = (await res.json()) as { has_demo_project?: boolean };
                            if (data.has_demo_project) setDemoProjectId("__server__");
                            setChecked(true);
                            setProbing(false);
                        }
                        return;
                    }
                    if (res.status === 401 || res.status === 404) {
                        logout();
                        if (!cancelled) setProbing(false);
                        return;
                    }
                    // Server error (500/502/503): show retryable error.
                    if (!cancelled) {
                        setError("Server error. Try again in a moment.");
                        setProbing(false);
                    }
                    return;
                }
                // No token — check if client auth is active.
                const probe = await fetch("/api/auth/me");
                if (probe.status === 401) {
                    // Auth is active, show the login page.
                    if (!cancelled) {
                        setChecked(true);
                        setProbing(false);
                    }
                    return;
                }
                if (probe.status === 404) {
                    // Route doesn't exist: client auth is not configured.
                    if (!cancelled) {
                        setChecked(false);
                        setProbing(false);
                    }
                    return;
                }
                // Any other status (502, 503, etc.): don't persist authEnabled=false.
                if (!cancelled) {
                    setError("Could not reach the server. Check your connection and try again.");
                    setProbing(false);
                }
            } catch {
                // Network failure: show retryable error regardless of token state.
                if (!cancelled) {
                    setError("Could not reach the server. Check your connection and try again.");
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
