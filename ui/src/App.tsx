/** Routes. Pages are lazy so each route ships its own chunk. */
import { Suspense, lazy } from "react";
import { Skeleton } from "antd";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./app/AppShell";
import { AuthGate } from "./app/AuthGate";
import { useAuthStore } from "./store/auth";
import { NotFoundPage } from "./pages/NotFoundPage";

function TeamOnly({ children }: { children: React.ReactNode }) {
    const role = useAuthStore((s) => s.user?.role);
    if (role === "client") return <Navigate to="/projects" replace />;
    return <>{children}</>;
}

const ProjectsPage = lazy(() =>
    import("./pages/projects/ProjectsPage").then((m) => ({ default: m.ProjectsPage })),
);
const ProjectLayout = lazy(() =>
    import("./pages/project/ProjectLayout").then((m) => ({ default: m.ProjectLayout })),
);
const OverviewPage = lazy(() =>
    import("./pages/project/OverviewPage").then((m) => ({ default: m.OverviewPage })),
);
const BattlegroundPage = lazy(() =>
    import("./pages/project/BattlegroundPage").then((m) => ({ default: m.BattlegroundPage })),
);
const PromptsPage = lazy(() =>
    import("./pages/project/PromptsPage").then((m) => ({ default: m.PromptsPage })),
);
const RunsPage = lazy(() =>
    import("./pages/project/RunsPage").then((m) => ({ default: m.RunsPage })),
);
const ActionsPage = lazy(() =>
    import("./pages/project/ActionsPage").then((m) => ({ default: m.ActionsPage })),
);
const VisibilityPage = lazy(() =>
    import("./pages/project/VisibilityPage").then((m) => ({ default: m.VisibilityPage })),
);
const CrawlerLogsPage = lazy(() =>
    import("./pages/project/CrawlerLogsPage").then((m) => ({ default: m.CrawlerLogsPage })),
);
const ReportsPage = lazy(() =>
    import("./pages/project/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const AtlasPage = lazy(() =>
    import("./pages/atlas/AtlasPage").then((m) => ({ default: m.AtlasPage })),
);
const TrendsPage = lazy(() =>
    import("./pages/trends/TrendsPage").then((m) => ({ default: m.TrendsPage })),
);
const CostsPage = lazy(() =>
    import("./pages/costs/CostsPage").then((m) => ({ default: m.CostsPage })),
);

const fallback = <Skeleton active paragraph={{ rows: 6 }} />;

export function App() {
    return (
        <AuthGate>
            <Routes>
                {/* Outside the shell: a redirect inside the animated outlet would be
                frozen with the exiting page and could fire again on the next
                navigation. */}
                <Route path="/" element={<Navigate to="/projects" replace />} />
                <Route element={<AppShell />}>
                    <Route
                        path="/projects"
                        element={
                            <Suspense fallback={fallback}>
                                <ProjectsPage />
                            </Suspense>
                        }
                    />
                    <Route
                        path="/projects/:id"
                        element={
                            <Suspense fallback={fallback}>
                                <ProjectLayout />
                            </Suspense>
                        }
                    >
                        <Route index element={<Navigate to="overview" replace />} />
                        <Route
                            path="overview"
                            element={
                                <Suspense fallback={fallback}>
                                    <OverviewPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="battleground"
                            element={
                                <Suspense fallback={fallback}>
                                    <BattlegroundPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="prompts"
                            element={
                                <Suspense fallback={fallback}>
                                    <PromptsPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="runs"
                            element={
                                <Suspense fallback={fallback}>
                                    <RunsPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="actions"
                            element={
                                <Suspense fallback={fallback}>
                                    <ActionsPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="visibility"
                            element={
                                <Suspense fallback={fallback}>
                                    <VisibilityPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="crawlers"
                            element={
                                <Suspense fallback={fallback}>
                                    <CrawlerLogsPage />
                                </Suspense>
                            }
                        />
                        <Route
                            path="reports"
                            element={
                                <Suspense fallback={fallback}>
                                    <ReportsPage />
                                </Suspense>
                            }
                        />
                    </Route>
                    <Route
                        path="/atlas"
                        element={
                            <TeamOnly>
                                <Suspense fallback={fallback}>
                                    <AtlasPage />
                                </Suspense>
                            </TeamOnly>
                        }
                    />
                    <Route
                        path="/trends"
                        element={
                            <TeamOnly>
                                <Suspense fallback={fallback}>
                                    <TrendsPage />
                                </Suspense>
                            </TeamOnly>
                        }
                    />
                    <Route
                        path="/costs"
                        element={
                            <TeamOnly>
                                <Suspense fallback={fallback}>
                                    <CostsPage />
                                </Suspense>
                            </TeamOnly>
                        }
                    />
                    <Route path="*" element={<NotFoundPage />} />
                </Route>
            </Routes>
        </AuthGate>
    );
}
