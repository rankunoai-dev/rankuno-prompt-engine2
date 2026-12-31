/**
 * Project list for the current user.
 * Client users see only their assigned projects (filtered server-side).
 * Master/analyst users see all projects.
 */
import { useProjects } from "@/api/queries";
import { useAuthStore } from "@/store/auth";

export function useViewProjects() {
    const result = useProjects();
    const user = useAuthStore((s) => s.user);
    const isClient = user?.role === "client";
    return { ...result, isClient };
}
