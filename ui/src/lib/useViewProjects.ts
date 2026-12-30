/**
 * Project list filtered by the current UI mode and user role.
 *
 * - Master/analyst: see all projects in both modes, real data.
 * - Client + c-deliverable: see only their assigned projects, real data.
 * - Client + beta-v: see only the demo project, anonymized entity names.
 */
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { useProjects } from "@/api/queries";
import { http } from "@/api/client";
import { useAuthStore } from "@/store/auth";
import { anonymizeProject, type AnonProject } from "./anonymize";
import type { Project } from "@/api/endpoints";

export function useViewProjects() {
    const result = useProjects();
    const user = useAuthStore((s) => s.user);
    const uiMode = useAuthStore((s) => s.uiMode);
    const demoProjectId = useAuthStore((s) => s.demoProjectId);

    const isClient = user?.role === "client";
    const isBetaV = uiMode === "beta-v";
    const needDemo = isClient && isBetaV && !!demoProjectId;

    const demoQuery = useQuery({
        queryKey: ["demo-project", demoProjectId],
        queryFn: ({ signal }) => http.get<Project>("/api/demo/project", { signal }),
        enabled: needDemo,
        staleTime: 60_000,
    });

    const filtered = useMemo(() => {
        if (!isClient) {
            // Master/analyst: see everything, no anonymization.
            return result.data;
        }

        if (isBetaV) {
            // Client in beta-v: show only the demo project, anonymized.
            if (!demoQuery.data) return [];
            return [
                anonymizeProject(demoQuery.data as unknown as AnonProject) as unknown as Project,
            ];
        }

        // Client in c-deliverable: the server already filtered by project_ids.
        return result.data;
    }, [result.data, demoQuery.data, isClient, isBetaV]);

    return {
        ...result,
        data: filtered,
        isLoading: result.isLoading || (needDemo && demoQuery.isLoading),
    };
}
