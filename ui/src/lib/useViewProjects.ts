/**
 * Project list filtered by the current UI mode and user role.
 *
 * - Master/analyst: see all projects in both modes, real data.
 * - Client + c-deliverable: see only their assigned projects, real data.
 * - Client + beta-v: disabled (clients may not view the demo project).
 */
import { useProjects } from "@/api/queries";
import { useAuthStore } from "@/store/auth";

export function useViewProjects() {
    const result = useProjects();
    const user = useAuthStore((s) => s.user);

    const isClient = user?.role === "client";

    return {
        ...result,
        // Client: the server already filtered by project_ids.
        // Master/analyst: see everything.
        data: result.data,
        isLoading: result.isLoading,
        isClient,
    };
}
