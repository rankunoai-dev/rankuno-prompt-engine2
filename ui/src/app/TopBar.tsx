import { Badge, Button, Dropdown, Segmented, Select, Tooltip } from "antd";
import {
    BulbOutlined,
    DesktopOutlined,
    LogoutOutlined,
    MoonOutlined,
    SearchOutlined,
    UserOutlined,
} from "@ant-design/icons";
import { useMatch, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { useActiveJobs } from "@/api/queries";
import { useViewProjects } from "@/lib/useViewProjects";
import { resetAnonymization } from "@/lib/anonymize";
import { useAuthStore, type UiMode } from "@/store/auth";
import { useUiStore, type ThemeMode } from "@/store/ui";

export function TopBar() {
    const navigate = useNavigate();
    const match = useMatch("/projects/:id/:tab");
    const { data: projects } = useViewProjects();
    const { data: active } = useActiveJobs();
    const theme = useUiStore((s) => s.theme);
    const setTheme = useUiStore((s) => s.setTheme);
    const setPaletteOpen = useUiStore((s) => s.setPaletteOpen);
    const lastProjectId = useUiStore((s) => s.lastProjectId);
    const setLastProjectId = useUiStore((s) => s.setLastProjectId);
    const qc = useQueryClient();
    const authUser = useAuthStore((s) => s.user);
    const authLogout = useAuthStore((s) => s.logout);
    const uiMode = useAuthStore((s) => s.uiMode);
    const setUiMode = useAuthStore((s) => s.setUiMode);
    const running = active?.length ?? 0;
    const currentId = match?.params.id;
    const tab = match?.params.tab ?? "overview";
    const activeId = currentId ?? lastProjectId ?? projects?.[0]?.id;

    const handleSwitch = (id: string) => {
        setLastProjectId(id);
        const selected = projects?.find((p) => p.id === id);
        const path = window.location.pathname;
        if (match) {
            navigate(`/projects/${id}/${tab}`);
        } else if (path.startsWith("/atlas")) {
            const search = selected?.client.lob
                ? `?lob=${encodeURIComponent(selected.client.lob)}`
                : "";
            navigate(`/atlas${search}`);
        } else if (path.startsWith("/trends")) {
            navigate(`/trends?project=${id}`);
        } else {
            navigate(`/projects/${id}/overview`);
        }
    };

    const handleModeSwitch = (mode: UiMode) => {
        setUiMode(mode);
        navigate("/projects");
    };

    return (
        <div style={{ display: "flex", alignItems: "center", gap: 12, width: "100%" }}>
            <Select
                aria-label="Switch project"
                placeholder="Switch project"
                value={activeId && projects?.some((p) => p.id === activeId) ? activeId : undefined}
                onChange={handleSwitch}
                style={{ minWidth: 240 }}
                options={(projects ?? []).map((p) => ({
                    value: p.id,
                    label: `${p.name} · ${p.client.brand_name}`,
                }))}
                showSearch
                optionFilterProp="label"
                size="middle"
            />
            <Badge
                count={running ? `${running} run${running > 1 ? "s" : ""} in progress` : 0}
                color="var(--ant-color-primary)"
                style={{ fontWeight: 500 }}
                aria-live="polite"
            />
            <div style={{ flex: 1 }} />
            {authUser && authUser.role !== "client" && (
                <Tooltip title="Switch between simple client view and full analyst view">
                    <Segmented<UiMode>
                        aria-label="UI mode"
                        value={uiMode}
                        onChange={handleModeSwitch}
                        options={[
                            { value: "c-deliverable", label: "Client" },
                            { value: "beta-v", label: "Full" },
                        ]}
                    />
                </Tooltip>
            )}
            <Button
                icon={<SearchOutlined />}
                onClick={() => setPaletteOpen(true)}
                aria-label="Open command palette"
            >
                <span>Jump to…</span> <span className="pe-kbd">Ctrl K</span>
            </Button>
            <Tooltip title="Theme">
                <Segmented<ThemeMode>
                    aria-label="Theme"
                    value={theme}
                    onChange={(v) => setTheme(v)}
                    options={[
                        { value: "system", icon: <DesktopOutlined aria-label="System theme" /> },
                        { value: "light", icon: <BulbOutlined aria-label="Light theme" /> },
                        { value: "dark", icon: <MoonOutlined aria-label="Dark theme" /> },
                    ]}
                />
            </Tooltip>
            {authUser && (
                <Dropdown
                    menu={{
                        items: [
                            {
                                key: "user",
                                label: `${authUser.display_name || authUser.username} (${authUser.role})`,
                                disabled: true,
                            },
                            { type: "divider" },
                            {
                                key: "logout",
                                icon: <LogoutOutlined />,
                                label: "Sign out",
                                onClick: () => {
                                    fetch("/api/auth/logout", {
                                        method: "POST",
                                        headers: {
                                            Authorization: `Bearer ${useAuthStore.getState().token}`,
                                        },
                                    }).catch(() => {});
                                    authLogout();
                                    qc.clear();
                                    resetAnonymization();
                                },
                            },
                        ],
                    }}
                    placement="bottomRight"
                >
                    <Button icon={<UserOutlined />}>
                        {authUser.display_name || authUser.username}
                    </Button>
                </Dropdown>
            )}
        </div>
    );
}
