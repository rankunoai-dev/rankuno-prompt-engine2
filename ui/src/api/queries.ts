/**
 * TanStack Query hooks: one key family per resource so mutations can
 * invalidate the minimum. Every fetch receives the query's abort signal, so
 * leaving a route cancels its in-flight requests.
 */
import {
    useMutation,
    useQuery,
    useQueryClient,
    type QueryClient,
    type UseQueryOptions,
} from "@tanstack/react-query";
import {
    endpoints,
    type ActionUpdate,
    type AlertDestinationUpdate,
    type BrandFilters,
    type AdviceRuling,
    type BrandThemeFilters,
    type BrandTrendFilters,
    type Engine,
    type ReportRecord,
    type ReportRequest,
    type WorkbookRequest,
    type RunJob,
    type SamplingPolicy,
    type ThemeRuling,
} from "./endpoints";

export const qk = {
    health: () => ["health"] as const,
    options: () => ["options"] as const,
    projects: () => ["projects"] as const,
    project: (id: string) => ["projects", id] as const,
    prompts: (id: string) => ["projects", id, "prompts"] as const,
    results: (id: string) => ["projects", id, "results"] as const,
    sampling: (id: string, policy: string | null) =>
        ["projects", id, "sampling", policy ?? "own"] as const,
    runs: (id: string) => ["projects", id, "runs"] as const,
    crawls: (id: string) => ["projects", id, "crawls"] as const,
    positions: (id: string, cid: string | null) => ["projects", id, "positions", cid] as const,
    projectJobs: (id: string) => ["projects", id, "jobs"] as const,
    insights: (id: string, cid: string | null) => ["projects", id, "insights", cid] as const,
    samples: (id: string, promptId: string, engine: string, runId: string | null) =>
        ["projects", id, "samples", promptId, engine, runId] as const,
    activeJobs: () => ["jobs", "active"] as const,
    job: (jobId: string) => ["jobs", jobId] as const,
    costs: (projectId: string | undefined, days: number | undefined, excludeSource?: string) =>
        ["costs", projectId ?? "all", days ?? "all", excludeSource ?? "none"] as const,
    atlas: (lob: string | null) => ["atlas", lob ?? "all"] as const,
    reports: (id: string) => ["projects", id, "reports"] as const,
    alerts: (id: string) => ["projects", id, "alerts"] as const,
    alertHistory: (id: string) => ["projects", id, "alerts", "history"] as const,
    crawlerBots: () => ["crawler-bots"] as const,
    crawlerLogs: (id: string, days: number) => ["projects", id, "crawler-logs", days] as const,
    visibility: (id: string, period: string, engines: string[]) =>
        ["projects", id, "visibility", period, [...engines].sort().join(",")] as const,
    brandPerformance: (id: string, f: BrandFilters) =>
        [
            "projects",
            id,
            "brand-performance",
            f.period,
            f.from ?? "",
            f.to ?? "",
            [...f.engines].sort().join(","),
            f.topic ?? "",
            f.names ?? "",
        ] as const,
    brandSentiment: (id: string, f: BrandFilters) =>
        [
            "projects",
            id,
            "brand-performance",
            "sentiment",
            f.period,
            f.from ?? "",
            f.to ?? "",
            [...f.engines].sort().join(","),
            f.topic ?? "",
            f.names ?? "",
        ] as const,
    brandThemes: (id: string, f: BrandThemeFilters) =>
        [
            "projects",
            id,
            "brand-performance",
            "themes",
            f.period,
            f.from ?? "",
            f.to ?? "",
            [...f.engines].sort().join(","),
            f.topic ?? "",
            f.names ?? "",
            f.brand ?? "",
        ] as const,
    brandAdvice: (id: string, f: BrandFilters) =>
        [
            "projects",
            id,
            "brand-performance",
            "advice",
            f.period,
            f.from ?? "",
            f.to ?? "",
            [...f.engines].sort().join(","),
            f.topic ?? "",
            f.names ?? "",
        ] as const,
    brandTrend: (id: string, f: BrandTrendFilters) =>
        [
            "projects",
            id,
            "brand-performance",
            "trend",
            f.grain,
            f.matched,
            f.from ?? "",
            f.to ?? "",
            [...f.engines].sort().join(","),
            f.topic ?? "",
            f.names ?? "",
        ] as const,
};

export const isActiveJob = (job: RunJob | null | undefined): boolean =>
    !!job && (job.state === "queued" || job.state === "running");

export function useOptions() {
    return useQuery({
        queryKey: qk.options(),
        queryFn: ({ signal }) => endpoints.options({ signal }),
        staleTime: Infinity,
    });
}

export function useProjects() {
    return useQuery({
        queryKey: qk.projects(),
        queryFn: ({ signal }) => endpoints.projects({ signal }),
    });
}

export function useProject(id: string | undefined) {
    return useQuery({
        queryKey: qk.project(id ?? ""),
        queryFn: ({ signal }) => endpoints.project(id!, { signal }),
        enabled: !!id,
    });
}

export function usePrompts(id: string | undefined) {
    return useQuery({
        queryKey: qk.prompts(id ?? ""),
        queryFn: ({ signal }) => endpoints.prompts(id!, { signal }),
        enabled: !!id,
    });
}

/**
 * Upload a prompt list file.
 *
 * `preview` reads the file without writing anything, so the caller can show
 * the parse first. Only a real import invalidates the prompt list.
 */
export function useImportPromptFile(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: ({
            filename,
            bytes,
            preview,
        }: {
            filename: string;
            bytes: ArrayBuffer;
            preview?: boolean;
        }) => endpoints.importPromptFile(projectId, filename, bytes, preview ?? false),
        onSuccess: (_result, variables) => {
            if (!variables.preview) {
                void client.invalidateQueries({ queryKey: qk.prompts(projectId) });
            }
        },
    });
}

export function useResults(id: string | undefined) {
    return useQuery({
        queryKey: qk.results(id ?? ""),
        queryFn: ({ signal }) => endpoints.results(id!, { signal }),
        enabled: !!id,
    });
}

/** Stability of every prompt and platform pair, and the next crawl's call plan. */
export function useSampling(id: string | undefined, policy: SamplingPolicy | null = null) {
    return useQuery({
        queryKey: qk.sampling(id ?? "", policy),
        queryFn: ({ signal }) => endpoints.sampling(id!, policy, { signal }),
        enabled: !!id,
        staleTime: 60_000,
    });
}

export function useRuns(id: string | undefined) {
    return useQuery({
        queryKey: qk.runs(id ?? ""),
        queryFn: ({ signal }) => endpoints.runs(id!, { signal }),
        enabled: !!id,
    });
}

export function useCrawls(id: string | undefined) {
    return useQuery({
        queryKey: qk.crawls(id ?? ""),
        queryFn: ({ signal }) => endpoints.crawls(id!, { signal }),
        enabled: !!id,
    });
}

export function usePositions(id: string | undefined, consolidationId: string | null = null) {
    return useQuery({
        queryKey: qk.positions(id ?? "", consolidationId),
        queryFn: ({ signal }) => endpoints.positions(id!, consolidationId, { signal }),
        enabled: !!id,
    });
}

export function useInsights(id: string | undefined, consolidationId: string | null = null) {
    return useQuery({
        queryKey: qk.insights(id ?? "", consolidationId),
        queryFn: ({ signal }) => endpoints.insights(id!, consolidationId, { signal }),
        enabled: !!id,
    });
}

export function useSamples(
    id: string | undefined,
    params: { prompt_id: string; engine: Engine; run_id?: string | null } | null,
) {
    return useQuery({
        queryKey: qk.samples(
            id ?? "",
            params?.prompt_id ?? "",
            params?.engine ?? "",
            params?.run_id ?? null,
        ),
        queryFn: ({ signal }) => endpoints.samples(id!, params!, { signal }),
        enabled: !!id && !!params,
    });
}

export function useProjectJobs(id: string | undefined) {
    return useQuery({
        queryKey: qk.projectJobs(id ?? ""),
        queryFn: ({ signal }) => endpoints.projectJobs(id!, { signal }),
        enabled: !!id,
    });
}

/** Header badge and rail dots: every active job, polled every 5 s. */
export function useActiveJobs() {
    return useQuery({
        queryKey: qk.activeJobs(),
        queryFn: ({ signal }) => endpoints.jobs(true, { signal }),
        refetchInterval: 5000,
    });
}

/** One job, polled every second while it is queued or running. */
export function useJob(jobId: string | null, options?: Partial<UseQueryOptions<RunJob>>) {
    return useQuery({
        queryKey: qk.job(jobId ?? ""),
        queryFn: ({ signal }) => endpoints.job(jobId!, { signal }),
        enabled: !!jobId,
        refetchInterval: (query) => (isActiveJob(query.state.data) ? 1000 : false),
        ...options,
    });
}

export function useCosts(params: { project_id?: string; days?: number; exclude_source?: string }) {
    return useQuery({
        queryKey: qk.costs(params.project_id, params.days, params.exclude_source),
        queryFn: ({ signal }) => endpoints.costs(params, { signal }),
    });
}

/** With no `lob` this fetches every client's data (10 MB+): hold `enabled` until the lob is known. */
export function useAtlas(lob: string | null, enabled = true) {
    return useQuery({
        enabled,
        queryKey: qk.atlas(lob),
        queryFn: ({ signal }) => endpoints.atlas(lob, { signal }),
    });
}

/** Everything a finished run can change for one project. */
export function invalidateProjectData(client: QueryClient, projectId: string) {
    const keys = [
        qk.results(projectId),
        qk.runs(projectId),
        qk.crawls(projectId),
        qk.projectJobs(projectId),
        ["projects", projectId, "positions"],
        ["projects", projectId, "insights"],
        ["costs"],
        ["atlas"],
    ];
    return Promise.all(keys.map((queryKey) => client.invalidateQueries({ queryKey })));
}

export function useUpdateAction(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: ({ actionId, body }: { actionId: string; body: ActionUpdate }) =>
            endpoints.updateAction(projectId, actionId, body),
        onSuccess: () =>
            client.invalidateQueries({ queryKey: ["projects", projectId, "insights"] }),
    });
}

// -- Reports, workbooks and alerting (ADR 0024, ADR 0029) --------------------

/** A report is generated in the background, so the list polls while one is live. */
export function useReports(id: string | undefined) {
    return useQuery({
        queryKey: qk.reports(id ?? ""),
        queryFn: ({ signal }) => endpoints.reports(id!, undefined, { signal }),
        enabled: !!id,
        refetchInterval: (query) => {
            const rows = (query.state.data ?? []) as ReportRecord[];
            const working = rows.some((r) => r.state === "queued" || r.state === "running");
            return working ? 2000 : false;
        },
    });
}

export function useCreateReport(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (body: ReportRequest) => endpoints.createReport(projectId, body),
        onSuccess: () => client.invalidateQueries({ queryKey: qk.reports(projectId) }),
    });
}

/** Queue a data workbook (ADR 0029). Same list, same polling, same download. */
export function useCreateWorkbook(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (body: WorkbookRequest) => endpoints.createWorkbook(projectId, body),
        onSuccess: () => client.invalidateQueries({ queryKey: qk.reports(projectId) }),
    });
}

export function useDeleteReport(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (reportId: string) => endpoints.deleteReport(projectId, reportId),
        onSuccess: () => client.invalidateQueries({ queryKey: qk.reports(projectId) }),
    });
}

export function useUploadLogo(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (file: Blob) => endpoints.uploadLogo(projectId, file),
        onSuccess: () => client.invalidateQueries({ queryKey: qk.project(projectId) }),
    });
}

export function useAlerts(id: string | undefined) {
    return useQuery({
        queryKey: qk.alerts(id ?? ""),
        queryFn: ({ signal }) => endpoints.alerts(id!, { signal }),
        enabled: !!id,
    });
}

export function useAlertHistory(id: string | undefined) {
    return useQuery({
        queryKey: qk.alertHistory(id ?? ""),
        queryFn: ({ signal }) => endpoints.alertHistory(id!, { signal }),
        enabled: !!id,
    });
}

export function useSaveAlerts(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (body: AlertDestinationUpdate) => endpoints.setAlerts(projectId, body),
        onSuccess: () => client.invalidateQueries({ queryKey: ["projects", projectId, "alerts"] }),
    });
}

// -- Visibility overview (ADR 0034) ------------------------------------------

/** Recomputed from stored answers on every read; a new crawl is the only thing that changes it. */
export function useVisibility(id: string | undefined, period: string, engines: string[]) {
    return useQuery({
        queryKey: qk.visibility(id ?? "", period, engines),
        queryFn: ({ signal }) => endpoints.visibility(id!, period, engines, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

// -- Brand performance (ADR 0039) ---------------------------------------------

/** Counted from stored answers on every read. The last view stays up while a filter loads. */
export function useBrandPerformance(id: string | undefined, filters: BrandFilters) {
    return useQuery({
        queryKey: qk.brandPerformance(id ?? "", filters),
        queryFn: ({ signal }) => endpoints.brandPerformance(id!, filters, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

/** Every scored sentence of the scope (ADR 0044). Reads only; scoring is a paid pass. */
export function useBrandSentiment(id: string | undefined, filters: BrandFilters) {
    return useQuery({
        queryKey: qk.brandSentiment(id ?? "", filters),
        queryFn: ({ signal }) => endpoints.brandSentiment(id!, filters, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

/** Every period read again on each request; the last view stays up while a switch loads. */
export function useBrandTrend(id: string | undefined, filters: BrandTrendFilters) {
    return useQuery({
        queryKey: qk.brandTrend(id ?? "", filters),
        queryFn: ({ signal }) => endpoints.brandTrend(id!, filters, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

/** Counted from stored sentences on each request; the last view stays up while a filter loads. */
export function useBrandThemes(id: string | undefined, filters: BrandThemeFilters) {
    return useQuery({
        queryKey: qk.brandThemes(id ?? "", filters),
        queryFn: ({ signal }) => endpoints.brandThemes(id!, filters, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

/** Approve, dismiss, rename or merge a theme, then read the themes again. */
export function useRuleTheme(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: ({ themeKey, body }: { themeKey: string; body: ThemeRuling }) =>
            endpoints.ruleTheme(projectId, themeKey, body),
        onSuccess: () =>
            client.invalidateQueries({
                queryKey: ["projects", projectId, "brand-performance", "themes"],
            }),
    });
}

/** Priorities are counted on each request; stored advice is set beside today's facts. */
export function useBrandAdvice(id: string | undefined, filters: BrandFilters) {
    return useQuery({
        queryKey: qk.brandAdvice(id ?? "", filters),
        queryFn: ({ signal }) => endpoints.brandAdvice(id!, filters, { signal }),
        enabled: !!id,
        placeholderData: (previous) => previous,
    });
}

/** Approve or dismiss an advice card, or take the ruling back, then read the advice again. */
export function useRuleAdvice(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: ({ adviceId, body }: { adviceId: string; body: AdviceRuling }) =>
            endpoints.ruleAdvice(projectId, adviceId, body),
        onSuccess: () =>
            client.invalidateQueries({
                queryKey: ["projects", projectId, "brand-performance", "advice"],
            }),
    });
}

// -- Inbound crawler logs (ADR 0022) ----------------------------------------

/** The bot catalogue is static for the session; the import pre-filter keys on it. */
export function useCrawlerBots() {
    return useQuery({
        queryKey: qk.crawlerBots(),
        queryFn: ({ signal }) => endpoints.crawlerBots({ signal }),
        staleTime: Infinity,
    });
}

export function useCrawlerLogs(id: string | undefined, days: number) {
    return useQuery({
        queryKey: qk.crawlerLogs(id ?? "", days),
        queryFn: ({ signal }) => endpoints.crawlerLogs(id!, days, { signal }),
        enabled: !!id,
    });
}

export function useDeleteCrawlerImport(projectId: string) {
    const client = useQueryClient();
    return useMutation({
        mutationFn: (importId: string) => endpoints.deleteCrawlerImport(projectId, importId),
        onSuccess: () =>
            client.invalidateQueries({ queryKey: ["projects", projectId, "crawler-logs"] }),
    });
}

/** Invalidate everything an import changes: the view, the cards and the actions. */
export function useCrawlerRefresh(projectId: string) {
    const client = useQueryClient();
    return () =>
        Promise.all([
            client.invalidateQueries({ queryKey: ["projects", projectId, "crawler-logs"] }),
            client.invalidateQueries({ queryKey: ["projects", projectId, "insights"] }),
        ]);
}
