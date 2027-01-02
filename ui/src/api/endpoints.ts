/**
 * One function per route. Return types are the generated OpenAPI shapes.
 */
import { http, type RequestOptions, type Schemas } from "./client";

/**
 * Pydantic serialises every field of a response model, but fields declared with
 * `default_factory` carry no `default` in the OpenAPI document and are therefore
 * emitted as optional. `Complete` removes that optionality on response shapes
 * only; request bodies keep the generated (partial) types.
 */
export type Complete<T> = T extends (infer U)[]
    ? Complete<U>[]
    : T extends object
      ? { [K in keyof T]-?: Complete<T[K]> }
      : T;

export type Project = Complete<Schemas["Project"]>;
export type Locale = Complete<Schemas["Locale"]>;
export type Brand = Complete<Schemas["Brand"]>;

// Executive reports and alerting (ADR 0024); data workbooks (ADR 0029).
export type ReportRecord = Complete<Schemas["ReportRecord"]>;
export type ReportRequest = Schemas["ReportRequest"];
export type ExportKind = Schemas["ExportKind"];
export type ExportFormat = Schemas["ExportFormat"];
export type DownloadFormat = Schemas["DownloadFormat"];
export type WorkbookRequest = Schemas["WorkbookRequest"];
export type ReportState = Schemas["ReportState"];
export type NarrativeSource = Schemas["NarrativeSource"];
export type AlertDestinationView = Complete<Schemas["AlertDestinationView"]>;
export type AlertDestinationUpdate = Schemas["AlertDestinationUpdate"];
export type AlertRecord = Complete<Schemas["AlertRecord"]>;
export type AlertRule = Schemas["AlertRule"];

// Inbound crawler logs (ADR 0022).
export type BotSpecOut = Complete<Schemas["BotSpecOut"]>;
export type CrawlerImportResult = Complete<Schemas["CrawlerImportResult"]>;
export type CrawlerImportRecord = Complete<Schemas["CrawlerImportRecord"]>;
export type CrawlerLogView = Complete<Schemas["CrawlerLogView"]>;
export type BotSummary = Complete<Schemas["BotSummary"]>;
export type CrawlerDay = Complete<Schemas["CrawlerDay"]>;
export type FunnelPage = Complete<Schemas["FunnelPage"]>;
export type PageFetches = Complete<Schemas["PageFetches"]>;
export type FetchedNotCited = Complete<Schemas["FetchedNotCited"]>;
export type RangesSnapshot = Complete<Schemas["RangesSnapshot"]>;

// The visibility overview (ADR 0034).
export type VisibilityOverview = Complete<Schemas["VisibilityOverview"]>;
export type VisibilityRate = Complete<Schemas["VisibilityRate"]>;
export type VisibilityPlatform = Complete<Schemas["VisibilityPlatform"]>;
export type VisibilityTopic = Complete<Schemas["VisibilityTopic"]>;
export type VisibilityPrompt = Complete<Schemas["VisibilityPrompt"]>;
export type VisibilitySource = Complete<Schemas["VisibilitySource"]>;
export type VisibilityPage = Complete<Schemas["VisibilityPage"]>;
export type VisibilityBrand = Complete<Schemas["VisibilityBrand"]>;
export type VisibilityCitationMix = Complete<Schemas["VisibilityCitationMix"]>;
export type VisibilityPageType = Complete<Schemas["VisibilityPageType"]>;
export type VisibilitySentiment = Complete<Schemas["VisibilitySentiment"]>;
// Brand performance (ADR 0039).
export type BrandPerformance = Complete<Schemas["BrandPerformance"]>;
export type BrandRow = Complete<Schemas["BrandRow"]>;
export type BrandSentimentView = Complete<Schemas["BrandSentimentView"]>;
export type SentimentBrand = Complete<Schemas["SentimentBrand"]>;
export type SentimentPhrase = Complete<Schemas["SentimentPhrase"]>;
export type SentimentPlatform = Complete<Schemas["SentimentPlatform"]>;
export type SentimentSentence = Complete<Schemas["SentimentSentence"]>;
export type SentimentSource = Complete<Schemas["SentimentSource"]>;
export type SentimentTally = Complete<Schemas["SentimentTally"]>;
export type SentimentTopic = Complete<Schemas["SentimentTopic"]>;
export type BrandTally = Complete<Schemas["BrandTally"]>;
export type BrandTopic = Complete<Schemas["BrandTopic"]>;
export type QuestionRow = Complete<Schemas["QuestionRow"]>;
export type QuestionEngine = Complete<Schemas["QuestionEngine"]>;
export type SourceRow = Complete<Schemas["SourceRow"]>;
export type QuestionKind = Schemas["QuestionRow"]["names"];
// Brand performance over time (ADR 0040).
export type BrandTrend = Complete<Schemas["BrandTrend"]>;
export type TrendBrand = Complete<Schemas["TrendBrand"]>;
export type TrendCell = Complete<Schemas["TrendCell"]>;
export type TrendPoint = Complete<Schemas["TrendPoint"]>;
export type TrendChange = Complete<Schemas["TrendChange"]>;
export type TrendGrain = Schemas["TrendScope"]["grain"];
// What the answers say, by theme (ADR 0041).
export type BrandThemes = Complete<Schemas["BrandThemes"]>;
export type ThemeRow = Complete<Schemas["ThemeRow"]>;
export type ThemeTally = Complete<Schemas["ThemeTally"]>;
export type ThemeQuote = Complete<Schemas["ThemeQuote"]>;
export type ThemeCoverage = Complete<Schemas["ThemeCoverage"]>;
export type BrandTheme = Complete<Schemas["BrandTheme"]>;
export type ThemeRuling = Schemas["ThemeRuling"];
export type ThemeStatus = Schemas["ThemeRow"]["status"];
// Priorities and advice (ADR 0042).
export type BrandAdvice = Complete<Schemas["BrandAdvice"]>;
export type Priority = Complete<Schemas["Priority"]>;
export type AdviceFact = Complete<Schemas["AdviceFact"]>;
export type AdviceFactChange = Complete<Schemas["AdviceFactChange"]>;
export type AdviceCard = Complete<Schemas["AdviceCard"]>;
export type AdviceRuling = Schemas["AdviceRuling"];
export type AdviceStatus = Schemas["AdviceCard"]["status"];
export type AdviceSection = Schemas["AdviceCard"]["section"];
/**
 * The page's filters; an empty list or `null` keeps everything. `from` and
 * `to` are days (2026-12-01); either one set wins over `period`.
 */
export interface BrandFilters {
    period: string;
    from: string | null;
    to: string | null;
    engines: string[];
    topic: string | null;
    names: QuestionKind | null;
}
/** The trend reads every period, so it takes days but no `period`. */
export interface BrandTrendFilters extends Omit<BrandFilters, "period"> {
    grain: TrendGrain;
    /** Count only the questions asked in every period shown. */
    matched: boolean;
}
/** The page's filters, and the brand whose sentences are quoted (`null`: the client). */
export interface BrandThemeFilters extends BrandFilters {
    brand: string | null;
}
export type ProjectAccess = Complete<Schemas["ProjectAccess"]>;
export type ProjectCredentials = Schemas["ProjectCredentials"];
export type ProjectCreate = Schemas["ProjectCreate"];
export type ProjectUpdate = Schemas["ProjectUpdate"];
export type ClientProfile = Complete<Schemas["ClientProfile"]>;
export type TrackedPrompt = Complete<Schemas["TrackedPrompt"]>;
export type TrackedPromptCreate = Schemas["TrackedPromptCreate"];
export type PromptFileResult = Complete<Schemas["PromptFileResult"]>;
export type ParsedPrompt = Complete<Schemas["ParsedPrompt"]>;
/** `clear_overrides` defaults to false on the server, so the body may omit it. */
export type TrackedPromptUpdate = Omit<Schemas["TrackedPromptUpdate"], "clear_overrides"> & {
    clear_overrides?: boolean;
};
export type PromptResult = Complete<Schemas["PromptResult"]>;
export type CitationSnapshot = Complete<Schemas["CitationSnapshot"]>;
export type Citation = Complete<Schemas["Citation"]>;
export type MentionSnippet = Complete<Schemas["MentionSnippet"]>;
export type OrganicRankSnapshot = Complete<Schemas["OrganicRankSnapshot"]>;
export type RunJob = Complete<Schemas["RunJob"]>;
export type RunProgress = Complete<Schemas["RunProgress"]>;
export type RunOutcome = Complete<Schemas["RunOutcome"]>;
export type RunRequest = Schemas["RunRequest"];
export type RunRow = Complete<Schemas["RunRow"]>;
export type ProjectRunRecord = Complete<Schemas["ProjectRunRecord"]>;
export type Consolidation = Complete<Schemas["Consolidation"]>;
export type ConsolidateRequest = Schemas["ConsolidateRequest"];
export type ConsolidatedPosition = Complete<Schemas["ConsolidatedPosition"]>;
export type PositionsView = Complete<Schemas["PositionsView"]>;
export type CostReport = Complete<Schemas["CostReport"]>;
export type VendorCost = Complete<Schemas["VendorCost"]>;
export type RunCost = Complete<Schemas["RunCost"]>;
export type DayCost = Complete<Schemas["DayCost"]>;
export type SamplingView = Complete<Schemas["SamplingView"]>;
export type SamplingDecision = Complete<Schemas["SamplingDecision"]>;
export type SamplingSummary = Complete<Schemas["SamplingSummary"]>;
export type SamplingPolicy = "fixed" | "save" | "reallocate";
export type CostRecommendation = Complete<Schemas["CostRecommendation"]>;
export type Engine = Schemas["Engine"];
export type JobState = Schemas["JobState"];

// Insight routes (cycle 0011).
export type Insights = Complete<Schemas["InsightsView"]>;
export type InsightBasis = Complete<Schemas["InsightBasis"]>;
export type EngineHealth = Complete<Schemas["EngineHealth"]>;
export type SentimentProfile = Complete<Schemas["SentimentProfile"]>;
export type SentimentCoverage = Complete<Schemas["SentimentCoverage"]>;
export type MentionContext = Complete<Schemas["MentionContext"]>;
export type InsightChange = Complete<Schemas["InsightChange"]>;
export type ActionCard = Complete<Schemas["ActionCard"]>;
export type ActionEvidence = Complete<Schemas["ActionEvidence"]>;
export type EvidenceQuote = Complete<Schemas["EvidenceQuote"]>;
export type ActionUpdate = Schemas["ActionUpdate"];
export type FanoutQuery = Complete<Schemas["FanoutQuery"]>;
export type ClaimEntry = Complete<Schemas["ClaimEntry"]>;
export type TrustShare = Complete<Schemas["TrustShare"]>;
export type RejectedPage = Complete<Schemas["RejectedPage"]>;
export type PageInventory = Complete<Schemas["PageInventory"]>;
export type PlacementProfile = Complete<Schemas["PlacementProfile"]>;
export type FreshnessProfile = Complete<Schemas["FreshnessProfile"]>;
export type AnswerSample = Complete<Schemas["AnswerSample"]>;
export type CitationClaim = Complete<Schemas["CitationClaim"]>;
export type SourceSnippet = Complete<Schemas["SourceSnippet"]>;
/** `verdict` is a plain string in the schema; these are the values the server emits. */
export type HealthVerdict = "winning" | "present" | "invisible" | "losing";

/** `/api/health` is declared as a free-form object; shape from `control_plane/app.py`. */
export interface Health {
    status: string;
    active_jobs: number;
}

/** `/api/options` is declared as a free-form object; shape from `control_plane/app.py`. */
export interface Options {
    engines: { value: Engine; label: string }[];
    intervals: { value: string; label: string }[];
    models: Partial<Record<Engine, { value: string; label: string }[]>>;
}

/** `/reports/prompt-atlas-data.json`; shape from `prompt_tracking/atlas_export.py`. */
export interface AtlasDataset {
    meta: {
        source: string;
        brand_name: string;
        lob: string;
        aliases: string[];
        domains: string[];
        competitor_domains: string[];
        exported_at: string;
    };
    prompts: AtlasPrompt[];
    snapshots: AtlasSnapshot[];
    runs: AtlasRun[];
}

export interface AtlasPrompt {
    prompt_id: string;
    lob: string;
    brand_name: string;
    prompt_text: string;
    prompt_type: string;
    core_keyword: string;
    subtopic: string;
    search_volume: number;
    search_intent: string;
    decision_stage: string;
    mapped_url: string | null;
    last_seen: string;
    content_gap: boolean;
    created_at: string;
    verdict?: string | null;
    verdict_reason?: string | null;
}

export interface AtlasSnapshot {
    prompt_id: string;
    run_id: string;
    engine: Engine;
    model: string;
    captured_at: string;
    samples: number;
    failed_samples: number;
    web_trigger_rate: number;
    client_cited_samples: number;
    client_citation_rate: number;
    client_cited: boolean;
    client_best_rank: number | null;
    client_mean_rank: number | null;
    cited_domains: string[];
    competitor_citations: Record<string, number>;
    answer_excerpt: string;
    mention_rate: number;
    mention_snippets: MentionSnippet[];
    competitor_mentions: Record<string, number>;
    citation_links: Citation[];
    client_urls: string[];
}

export interface AtlasRun {
    run_id: string;
    lob: string;
    brand_name: string;
    started_at: string;
    finished_at: string;
    prompts_selected: number;
    engine_calls: number;
    failed_engine_calls: number;
    estimated_cost_usd: number;
    semrush_units: number;
    report_path: string | null;
    warnings: string[];
}

const p = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const endpoints = {
    health: (o?: RequestOptions) => http.get<Health>("/api/health", o),
    options: (o?: RequestOptions) => http.get<Options>("/api/options", o),

    projects: (o?: RequestOptions) => http.get<Project[]>("/api/projects", o),
    project: (id: string, o?: RequestOptions) => http.get<Project>(p(id), o),
    createProject: (body: ProjectCreate) => http.post<Project>("/api/projects", body),
    updateProject: (id: string, body: ProjectUpdate) => http.put<Project>(p(id), body),
    deleteProject: (id: string) => http.del(p(id)),
    /** What the presented credential may do; `headers` probes one before it is stored. */
    projectAccess: (id: string, o?: RequestOptions) =>
        http.get<ProjectAccess>(`${p(id)}/access`, o),
    setProjectCredentials: (id: string, body: ProjectCredentials) =>
        http.put<ProjectAccess>(`${p(id)}/credentials`, body),

    prompts: (id: string, o?: RequestOptions) => http.get<TrackedPrompt[]>(`${p(id)}/prompts`, o),
    addPrompt: (id: string, body: TrackedPromptCreate) =>
        http.post<TrackedPrompt>(`${p(id)}/prompts`, body),
    importPrompts: (id: string, text: string) =>
        http.post<TrackedPrompt[]>(`${p(id)}/prompts/import`, { text }),
    /**
     * Upload a .xlsx, .docx, .csv or .txt prompt list.
     *
     * Takes bytes rather than a `File`: a File is only a `Blob` in its own
     * realm, so one handed over directly can be posted as the literal string
     * "[object File]". `filename` only tells the server which reader to use. With `preview` nothing is written, so the parse can be
     * checked before any prompt id is minted - an id is never recomputed
     * afterwards (ADR 0016).
     */
    importPromptFile: (id: string, filename: string, bytes: ArrayBuffer, preview = false) =>
        http.post<PromptFileResult>(
            `${p(id)}/prompts/import-file?filename=${encodeURIComponent(filename)}` +
                (preview ? "&preview=true" : ""),
            bytes,
        ),
    updatePrompt: (id: string, tid: string, body: TrackedPromptUpdate) =>
        http.put<TrackedPrompt>(`${p(id)}/prompts/${encodeURIComponent(tid)}`, body),
    deletePrompt: (id: string, tid: string) =>
        http.del(`${p(id)}/prompts/${encodeURIComponent(tid)}`),

    results: (id: string, o?: RequestOptions) => http.get<PromptResult[]>(`${p(id)}/results`, o),
    /** `policy` simulates another sampling policy; omitted, the project's own applies. */
    sampling: (id: string, policy?: SamplingPolicy | null, o?: RequestOptions) =>
        http.get<SamplingView>(`${p(id)}/sampling`, {
            ...o,
            query: { policy: policy ?? undefined },
        }),
    run: (id: string, body: RunRequest) => http.post<RunJob>(`${p(id)}/run`, body),
    projectJobs: (id: string, o?: RequestOptions) => http.get<RunJob[]>(`${p(id)}/jobs`, o),
    jobs: (active: boolean, o?: RequestOptions) =>
        http.get<RunJob[]>("/api/jobs", { ...o, query: { active } }),
    job: (jobId: string, o?: RequestOptions) =>
        http.get<RunJob>(`/api/jobs/${encodeURIComponent(jobId)}`, o),
    runs: (id: string, o?: RequestOptions) => http.get<RunRow[]>(`${p(id)}/runs`, o),
    crawls: (id: string, o?: RequestOptions) => http.get<ProjectRunRecord[]>(`${p(id)}/crawls`, o),
    consolidate: (id: string, body: ConsolidateRequest) =>
        http.post<Consolidation>(`${p(id)}/consolidate`, body),
    positions: (id: string, consolidationId?: string | null, o?: RequestOptions) =>
        http.get<PositionsView>(`${p(id)}/positions`, {
            ...o,
            query: { consolidation_id: consolidationId ?? undefined },
        }),
    costs: (
        params: { project_id?: string; days?: number; exclude_source?: string },
        o?: RequestOptions,
    ) => http.get<CostReport>("/api/costs", { ...o, query: params }),
    exportProject: (id: string, o?: RequestOptions) =>
        http.get<{ project: Project; prompts: TrackedPrompt[] }>(`${p(id)}/export`, o),
    atlas: (lob?: string | null, o?: RequestOptions) =>
        http.get<AtlasDataset>("/reports/prompt-atlas-data.json", {
            ...o,
            query: { lob: lob ?? undefined },
        }),

    // Insight routes (cycle 0011).
    insights: (id: string, consolidationId?: string | null, o?: RequestOptions) =>
        http.get<Insights>(`${p(id)}/insights`, {
            ...o,
            query: { consolidation_id: consolidationId ?? undefined },
        }),
    updateAction: (id: string, actionId: string, body: ActionUpdate) =>
        http.put<ActionCard>(`${p(id)}/actions/${encodeURIComponent(actionId)}`, body),
    samples: (
        id: string,
        params: { prompt_id: string; engine: Engine; run_id?: string | null },
        o?: RequestOptions,
    ) => http.get<AnswerSample[]>(`${p(id)}/samples`, { ...o, query: params }),

    // Executive reports and alerting (ADR 0024).
    reports: (id: string, kind?: ExportKind, o?: RequestOptions) =>
        http.get<ReportRecord[]>(`${p(id)}/reports${kind ? `?kind=${kind}` : ""}`, o),
    report: (id: string, reportId: string, o?: RequestOptions) =>
        http.get<ReportRecord>(`${p(id)}/reports/${encodeURIComponent(reportId)}`, o),
    createReport: (id: string, body: ReportRequest) =>
        http.post<ReportRecord>(`${p(id)}/reports`, body),
    createWorkbook: (id: string, body: WorkbookRequest) =>
        http.post<ReportRecord>(`${p(id)}/workbooks`, body),
    deleteReport: (id: string, reportId: string) =>
        http.del(`${p(id)}/reports/${encodeURIComponent(reportId)}`),
    /**
     * A plain URL for an anchor: the browser downloads the file itself.
     *
     * `format` picks one of a workbook's sibling files. The server validates it
     * against an enum and against what the report was asked for, so a bad value
     * is a 422 rather than a path.
     */
    reportDownloadUrl: (id: string, reportId: string, format?: DownloadFormat) =>
        `${p(id)}/reports/${encodeURIComponent(reportId)}/download` +
        (format ? `?format=${format}` : ""),
    uploadLogo: (id: string, file: Blob) =>
        http.post<{ logo_id: string }>(`${p(id)}/branding/logo`, file),
    logoUrl: (id: string) => `${p(id)}/branding/logo`,
    alerts: (id: string, o?: RequestOptions) =>
        http.get<AlertDestinationView>(`${p(id)}/alerts`, o),
    setAlerts: (id: string, body: AlertDestinationUpdate) =>
        http.put<AlertDestinationView>(`${p(id)}/alerts`, body),
    alertHistory: (id: string, o?: RequestOptions) =>
        http.get<AlertRecord[]>(`${p(id)}/alerts/history`, o),

    // Inbound crawler logs (ADR 0022).
    crawlerBots: (o?: RequestOptions) => http.get<BotSpecOut[]>("/api/crawler-logs/bots", o),
    crawlerLogs: (id: string, days: number, o?: RequestOptions) =>
        http.get<CrawlerLogView>(`${p(id)}/crawler-logs`, { ...o, query: { days } }),
    /** `engines` empty means every platform; the server takes one `engine` per value. */
    visibility: (id: string, period: string, engines: string[], o?: RequestOptions) => {
        const qs = new URLSearchParams({ period });
        for (const engine of engines) qs.append("engine", engine);
        return http.get<VisibilityOverview>(`${p(id)}/visibility?${qs.toString()}`, o);
    },
    brandPerformance: (id: string, f: BrandFilters, o?: RequestOptions) => {
        const qs = new URLSearchParams({ period: f.period });
        if (f.from) qs.set("from", f.from);
        if (f.to) qs.set("to", f.to);
        for (const engine of f.engines) qs.append("engine", engine);
        if (f.topic) qs.set("topic", f.topic);
        if (f.names) qs.set("names", f.names);
        return http.get<BrandPerformance>(`${p(id)}/brand-performance?${qs.toString()}`, o);
    },
    brandSentiment: (id: string, f: BrandFilters, o?: RequestOptions) => {
        const qs = new URLSearchParams({ period: f.period });
        if (f.from) qs.set("from", f.from);
        if (f.to) qs.set("to", f.to);
        for (const engine of f.engines) qs.append("engine", engine);
        if (f.topic) qs.set("topic", f.topic);
        if (f.names) qs.set("names", f.names);
        return http.get<BrandSentimentView>(
            `${p(id)}/brand-performance/sentiment?${qs.toString()}`,
            o,
        );
    },
    brandTrend: (id: string, f: BrandTrendFilters, o?: RequestOptions) => {
        const qs = new URLSearchParams({ grain: f.grain });
        if (f.from) qs.set("from", f.from);
        if (f.to) qs.set("to", f.to);
        for (const engine of f.engines) qs.append("engine", engine);
        if (f.topic) qs.set("topic", f.topic);
        if (f.names) qs.set("names", f.names);
        if (f.matched) qs.set("matched", "true");
        return http.get<BrandTrend>(`${p(id)}/brand-performance/trend?${qs.toString()}`, o);
    },
    brandThemes: (id: string, f: BrandThemeFilters, o?: RequestOptions) => {
        const qs = new URLSearchParams({ period: f.period });
        if (f.from) qs.set("from", f.from);
        if (f.to) qs.set("to", f.to);
        for (const engine of f.engines) qs.append("engine", engine);
        if (f.topic) qs.set("topic", f.topic);
        if (f.names) qs.set("names", f.names);
        if (f.brand) qs.set("brand", f.brand);
        return http.get<BrandThemes>(`${p(id)}/brand-performance/themes?${qs.toString()}`, o);
    },
    /** An owner's ruling on one theme. Calls no model and spends nothing. */
    ruleTheme: (id: string, themeKey: string, body: ThemeRuling) =>
        http.put<BrandTheme>(
            `${p(id)}/brand-performance/themes/${encodeURIComponent(themeKey)}`,
            body,
        ),
    /** The scope's priorities, counted on request, and the stored advice. Calls no model. */
    brandAdvice: (id: string, f: BrandFilters, o?: RequestOptions) => {
        const qs = new URLSearchParams({ period: f.period });
        if (f.from) qs.set("from", f.from);
        if (f.to) qs.set("to", f.to);
        for (const engine of f.engines) qs.append("engine", engine);
        if (f.topic) qs.set("topic", f.topic);
        if (f.names) qs.set("names", f.names);
        return http.get<BrandAdvice>(`${p(id)}/brand-performance/advice?${qs.toString()}`, o);
    },
    /** An owner's ruling on one advice card. Calls no model and spends nothing. */
    ruleAdvice: (id: string, adviceId: string, body: AdviceRuling) =>
        http.put<AdviceCard>(
            `${p(id)}/brand-performance/advice/${encodeURIComponent(adviceId)}`,
            body,
        ),
    /** Small, pre-filtered logs go as JSON; see `uploadCrawlerLog` for big ones. */
    importCrawlerLog: (id: string, text: string, note: string) =>
        http.post<CrawlerImportResult>(`${p(id)}/crawler-logs/import`, { text, note }),
    deleteCrawlerImport: (id: string, importId: string) =>
        http.del(`${p(id)}/crawler-logs/imports/${encodeURIComponent(importId)}`),
};
