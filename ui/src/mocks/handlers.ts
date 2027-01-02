/**
 * MSW handlers for every control-plane route, insight routes included.
 *
 * Fixtures are copies of the live API's responses for the existing projects
 * (17 Sep 2026). Mutations change an in-memory copy so tests and the mock
 * browser mode behave like the server; `resetMockState()` restores it.
 * Jobs advance one step per poll so progress UIs can be exercised without
 * spending a cent.
 */
import { HttpResponse, delay, http } from "msw";
import type {
    ActionCard,
    ActionUpdate,
    AdviceRuling,
    BrandAdvice,
    AlertDestinationUpdate,
    AlertDestinationView,
    AlertRecord,
    AnswerSample,
    BotSpecOut,
    CrawlerImportResult,
    CrawlerLogView,
    BrandPerformance,
    BrandSentimentView,
    BrandTheme,
    BrandThemes,
    BrandTrend,
    ThemeRuling,
    VisibilityOverview,
    AtlasDataset,
    ReportRecord,
    ReportRequest,
    WorkbookRequest,
    Insights,
    Consolidation,
    CostReport,
    Engine,
    Options,
    PositionsView,
    Project,
    ProjectAccess,
    ProjectCreate,
    ProjectCredentials,
    ProjectRunRecord,
    ProjectUpdate,
    PromptResult,
    RunJob,
    SamplingPolicy,
    RunRequest,
    RunRow,
    TrackedPrompt,
    TrackedPromptCreate,
    TrackedPromptUpdate,
} from "@/api/endpoints";
import { buildInsights, buildSamples, wilson } from "./insights";
import { buildSampling } from "./sampling";
import optionsFixture from "./fixtures/options.json";
import projectsFixture from "./fixtures/projects.json";
import promptsFixture from "./fixtures/prompts.json";
import promptsP2Fixture from "./fixtures/prompts_p2.json";
import resultsFixture from "./fixtures/results.json";
import resultsP2Fixture from "./fixtures/results_p2.json";
import runsFixture from "./fixtures/runs.json";
import runsP2Fixture from "./fixtures/runs_p2.json";
import costsFixture from "./fixtures/costs.json";
import costsProjectFixture from "./fixtures/costs_project.json";
import atlasFixture from "./fixtures/atlas.json";
import crawlerBotsFixture from "./fixtures/crawler_bots.json";
import crawlerLogsFixture from "./fixtures/crawler_logs.json";
import visibilityFixture from "./fixtures/visibility.json";
import brandAdviceFixture from "./fixtures/brand_advice.json";
import brandFixture from "./fixtures/brand_performance.json";
import brandSentimentFixture from "./fixtures/brand_sentiment.json";
import brandThemesFixture from "./fixtures/brand_themes.json";
import brandTrendFixture from "./fixtures/brand_trend.json";

export const PROJECT_ID = "e42161487b61";
export const PROJECT_2_ID = "44848df7cc57";

const clone = <T>(x: T): T => JSON.parse(JSON.stringify(x)) as T;
const now = () => new Date().toISOString();
let seq = 0;
const newId = () => `mock${(++seq).toString(16).padStart(8, "0")}`;

interface MockState {
    projects: Project[];
    prompts: Record<string, TrackedPrompt[]>;
    results: Record<string, PromptResult[]>;
    runs: Record<string, RunRow[]>;
    crawls: Record<string, ProjectRunRecord[]>;
    consolidations: Record<string, Consolidation[]>;
    positions: Record<string, PositionsView>;
    jobs: RunJob[];
    actions: Record<string, Record<string, ActionUpdate>>;
    /** Owner credential per protected project, as the `X-Project-Authorization` value. */
    credentials: Record<string, string>;
    /** Executive reports and alert destinations (ADR 0024). */
    reports: Record<string, ReportRecord[]>;
    /** Crawler-log view per project (ADR 0022). */
    crawlerLogs: Record<string, CrawlerLogView>;
    visibilityCalls: { period: string; engines: string[] }[];
    brandCalls: {
        period: string;
        from: string | null;
        to: string | null;
        engines: string[];
        topic: string | null;
        names: string | null;
    }[];
    brandSentimentCalls: {
        period: string;
        engines: string[];
        topic: string | null;
        names: string | null;
    }[];
    brandTrendCalls: {
        grain: string;
        matched: boolean;
        from: string | null;
        to: string | null;
        engines: string[];
        topic: string | null;
        names: string | null;
    }[];
    /** Themes per project (ADR 0041); a ruling changes them. `null`: no pass has run. */
    brandThemes: Record<string, BrandThemes | null>;
    brandThemeCalls: {
        period: string;
        from: string | null;
        to: string | null;
        engines: string[];
        topic: string | null;
        names: string | null;
        brand: string | null;
    }[];
    themeRulings: { themeKey: string; body: ThemeRuling }[];
    /** Priorities and advice per project (ADR 0042). `null`: gaps, and no card written. */
    brandAdvice: Record<string, BrandAdvice | null>;
    brandAdviceCalls: {
        period: string;
        from: string | null;
        to: string | null;
        engines: string[];
        topic: string | null;
        names: string | null;
    }[];
    adviceRulings: { adviceId: string; body: AdviceRuling }[];
    alerts: Record<string, AlertDestinationView & { webhook: string | null; emails: string[] }>;
    alertEvents: Record<string, AlertRecord[]>;
}

function fresh(): MockState {
    // Fixtures predate owner credentials (ADR 0019): every fixture project is open.
    const projects = clone(projectsFixture as unknown as Project[]).map((p) => ({
        ...p,
        protected: false,
        owner: null,
    }));
    const results = clone(resultsFixture as unknown as PromptResult[]);
    const crawl: ProjectRunRecord = {
        id: "crawl00000001",
        project_id: PROJECT_ID,
        started_at: "2026-09-17T06:15:20.000000Z",
        finished_at: "2026-09-17T06:42:59.785358Z",
        run_ids: (runsFixture as unknown as RunRow[]).map((r) => r.run_id),
        prompts_run: results.length,
        batches: 2,
        statuses: ["success", "success"],
        sampling: null,
        full: true,
    };
    return {
        projects,
        prompts: {
            [PROJECT_ID]: clone(promptsFixture as unknown as TrackedPrompt[]),
            [PROJECT_2_ID]: clone(promptsP2Fixture as unknown as TrackedPrompt[]),
        },
        results: {
            [PROJECT_ID]: results,
            [PROJECT_2_ID]: clone(resultsP2Fixture as unknown as PromptResult[]),
        },
        runs: {
            [PROJECT_ID]: clone(runsFixture as unknown as RunRow[]),
            [PROJECT_2_ID]: clone(runsP2Fixture as unknown as RunRow[]),
        },
        crawls: { [PROJECT_ID]: [crawl], [PROJECT_2_ID]: [] },
        consolidations: { [PROJECT_ID]: [], [PROJECT_2_ID]: [] },
        positions: {
            [PROJECT_ID]: { consolidation: null, positions: [], history: [], runs_since_last: 1 },
            [PROJECT_2_ID]: { consolidation: null, positions: [], history: [], runs_since_last: 0 },
        },
        jobs: [],
        actions: {},
        credentials: {},
        reports: {},
        crawlerLogs: {
            [PROJECT_ID]: clone(crawlerLogsFixture as unknown as CrawlerLogView),
        },
        visibilityCalls: [],
        brandCalls: [],
        brandSentimentCalls: [],
        brandTrendCalls: [],
        brandThemes: { [PROJECT_ID]: clone(brandThemesFixture as unknown as BrandThemes) },
        brandThemeCalls: [],
        themeRulings: [],
        brandAdvice: { [PROJECT_ID]: clone(brandAdviceFixture as unknown as BrandAdvice) },
        brandAdviceCalls: [],
        adviceRulings: [],
        alerts: {},
        alertEvents: {},
    };
}

export let mockState: MockState = fresh();
export function resetMockState(): void {
    mockState = fresh();
    seq = 0;
}

const notFound = (what: string) =>
    HttpResponse.json({ detail: `Not found: ${what}` }, { status: 404 });

const validation = (loc: string[], msg: string) =>
    HttpResponse.json(
        { detail: [{ loc: ["body", ...loc], msg, type: "value_error" }] },
        { status: 422 },
    );

function project(id: string): Project | undefined {
    return mockState.projects.find((p) => p.id === id);
}

const PROJECT_AUTH = "X-Project-Authorization";
const basic = (owner: string, password: string) => `Basic ${btoa(`${owner}:${password}`)}`;

/** Test helper: put an owner credential on an existing mock project. */
export function protectMockProject(id: string, owner: string, password: string): void {
    const p = project(id);
    if (!p) throw new Error(`No mock project ${id}`);
    p.protected = true;
    p.owner = owner;
    mockState.credentials[id] = basic(owner, password);
}

/**
 * Mirrors the server guard: reads fall through, a write to a protected project
 * without its credential is a 403 with the same `code` values.
 */
const ownerOnly = ({ request, params }: { request: Request; params: Record<string, unknown> }) => {
    if (request.method === "GET") return undefined;
    const id = String(params.id);
    const expected = mockState.credentials[id];
    const given = request.headers.get(PROJECT_AUTH);
    if (!expected || given === expected) return undefined;
    return HttpResponse.json(
        {
            detail: given
                ? "Wrong owner name or password for this project."
                : "This project is read-only. Unlock it with the owner credential to make changes.",
            code: given ? "project_credentials_invalid" : "project_locked",
            owner: project(id)?.owner ?? null,
        },
        { status: 403 },
    );
};

function validateProject(body: Partial<ProjectCreate>): ReturnType<typeof validation> | null {
    if (body.name !== undefined && body.name.trim().length === 0) {
        return validation(["name"], "String should have at least 1 character");
    }
    if (body.client && body.client.brand_name.trim().length === 0) {
        return validation(["client", "brand_name"], "String should have at least 1 character");
    }
    if (body.client && body.client.domains.length === 0) {
        return validation(
            ["client", "domains"],
            "List should have at least 1 item after validation",
        );
    }
    if (body.interval !== undefined && !/^(daily|weekly|monthly|\d+[hdw])$/.test(body.interval)) {
        return validation(["interval"], `Unknown interval: ${body.interval}`);
    }
    return null;
}

/** Advances a queued/running job one notch every time it is read. */
function advance(job: RunJob): RunJob {
    if (job.state === "queued") {
        job.state = "running";
        job.started_at = now();
        job.progress = {
            ...job.progress,
            phase: "audit",
            message: "Auditing prompts",
            checks_total: 8,
            batches_total: 1,
            updated_at: now(),
        };
        return job;
    }
    if (job.state === "running") {
        const pr = job.progress;
        const done = Math.min(pr.checks_total, pr.checks_done + 2);
        pr.checks_done = done;
        pr.engine_calls += 3;
        pr.percent = pr.checks_total ? Math.round((done / pr.checks_total) * 100) : 0;
        pr.message = `Prompt ${done} of ${pr.checks_total}`;
        pr.updated_at = now();
        if (done >= pr.checks_total) {
            job.state = "finished";
            job.finished_at = now();
            pr.phase = "done";
            pr.batches_done = 1;
            pr.message = "Finished";
            job.outcome = {
                project_id: job.project_id,
                started_at: job.started_at ?? now(),
                sampling: null,
                batches: 1,
                prompts_run: 4,
                run_ids: [newId()],
                statuses: ["success"],
                warnings: [],
                reason: "",
                project_run_id: newId(),
                consolidation_id: null,
            };
        }
    }
    return job;
}

export const liveHandlers = [
    http.get("/api/health", () =>
        HttpResponse.json({
            status: "ok",
            active_jobs: mockState.jobs.filter((j) => j.state === "queued" || j.state === "running")
                .length,
        }),
    ),
    http.get("/api/options", () => HttpResponse.json(optionsFixture as Options)),

    http.get("/api/projects", () => HttpResponse.json(mockState.projects)),
    http.post("/api/projects", async ({ request }) => {
        const body = (await request.json()) as ProjectCreate;
        const bad = validateProject(body);
        if (bad) return bad;
        const created = Object.assign(
            {
                engines: ["GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "PERPLEXITY", "GEMINI"],
                engine_models: {},
                interval: "daily",
                enabled: true,
                samples_per_engine: null,
                generate_prompts: false,
                track_keyword_rank: true,
                resolve_redirects: false,
                max_engine_calls: null,
                reuse_within_hours: null,
                consolidation_runs: 3,
                notes: "",
            },
            body,
            {
                id: newId(),
                created_at: now(),
                updated_at: now(),
                protected: !!body.credentials,
                owner: body.credentials?.owner ?? null,
            },
        ) as Project;
        delete (created as unknown as { credentials?: unknown }).credentials;
        if (body.credentials) {
            mockState.credentials[created.id] = basic(
                body.credentials.owner,
                body.credentials.password,
            );
        }
        mockState.projects.push(created);
        mockState.prompts[created.id] = [];
        mockState.results[created.id] = [];
        mockState.runs[created.id] = [];
        mockState.crawls[created.id] = [];
        mockState.positions[created.id] = {
            consolidation: null,
            positions: [],
            history: [],
            runs_since_last: 0,
        };
        return HttpResponse.json(created, { status: 201 });
    }),
    http.get("/api/projects/:id", ({ params }) => {
        const p = project(String(params.id));
        return p ? HttpResponse.json(p) : notFound(String(params.id));
    }),
    http.get("/api/projects/:id/access", ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const expected = mockState.credentials[id];
        const access: ProjectAccess = {
            protected: !!expected,
            owner: p.owner ?? null,
            can_write: !expected || request.headers.get(PROJECT_AUTH) === expected,
        };
        return HttpResponse.json(access);
    }),
    http.put("/api/projects/:id/credentials", async ({ params, request }) => {
        const id = String(params.id);
        const body = (await request.json()) as ProjectCredentials;
        protectMockProject(id, body.owner, body.password);
        const access: ProjectAccess = { protected: true, owner: body.owner, can_write: true };
        return HttpResponse.json(access);
    }),
    http.put("/api/projects/:id", async ({ params, request }) => {
        const p = project(String(params.id));
        if (!p) return notFound(String(params.id));
        const body = (await request.json()) as ProjectUpdate;
        const bad = validateProject(body as Partial<ProjectCreate>);
        if (bad) return bad;
        for (const [k, v] of Object.entries(body)) {
            if (v !== undefined && v !== null) (p as unknown as Record<string, unknown>)[k] = v;
        }
        p.updated_at = now();
        return HttpResponse.json(p);
    }),
    http.delete("/api/projects/:id", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        mockState.projects = mockState.projects.filter((p) => p.id !== id);
        return new HttpResponse(null, { status: 204 });
    }),

    http.get("/api/projects/:id/prompts", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(mockState.prompts[id] ?? []);
    }),
    http.post("/api/projects/:id/prompts/import", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const { text } = (await request.json()) as { text: string };
        const added: TrackedPrompt[] = [];
        for (const line of text.split(/\r?\n/)) {
            const [t, kw, sub] = line.split("|").map((s) => s.trim());
            if (!t || t.length < 3) continue;
            added.push(
                makePrompt(id, { prompt_text: t, keyword: kw || null, subtopic: sub || null }),
            );
        }
        if (!added.length) {
            return HttpResponse.json({ detail: "No prompts found in the text." }, { status: 400 });
        }
        mockState.prompts[id] = [...(mockState.prompts[id] ?? []), ...added];
        return HttpResponse.json(added);
    }),
    /**
     * The file reader. The real one parses .xlsx and .docx; here the body's
     * bytes are decoded as text, which is enough to prove the UI sends the
     * file and renders what came back.
     */
    http.post("/api/projects/:id/prompts/import-file", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const url = new URL(request.url);
        const filename = url.searchParams.get("filename") ?? "prompts.xlsx";
        const preview = url.searchParams.get("preview") === "true";
        const text = new TextDecoder().decode(await request.arrayBuffer());
        const parsed = text
            .split(/\r?\n/)
            .map((line) => line.split("|").map((part) => part.trim()))
            .filter((parts) => parts[0] && parts[0].length >= 3)
            .map((parts) => ({
                prompt_text: parts[0]!,
                keyword: parts[1] || null,
                subtopic: parts[2] || null,
            }));
        if (!parsed.length) {
            return HttpResponse.json(
                { detail: "No prompts were found in that file." },
                { status: 400 },
            );
        }
        if (preview) {
            return HttpResponse.json({
                filename,
                found: parsed.length,
                parsed,
                added: [],
                skipped: 0,
            });
        }
        const added = parsed.map((row) => makePrompt(id, row));
        mockState.prompts[id] = [...(mockState.prompts[id] ?? []), ...added];
        return HttpResponse.json({
            filename,
            found: parsed.length,
            parsed,
            added,
            skipped: 0,
        });
    }),
    http.post("/api/projects/:id/prompts", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const body = (await request.json()) as TrackedPromptCreate;
        if (!body.prompt_text || body.prompt_text.trim().length < 3) {
            return validation(["prompt_text"], "String should have at least 3 characters");
        }
        const created = makePrompt(id, body);
        mockState.prompts[id] = [...(mockState.prompts[id] ?? []), created];
        return HttpResponse.json(created, { status: 201 });
    }),
    http.put("/api/projects/:id/prompts/:tid", async ({ params, request }) => {
        const id = String(params.id);
        const list = mockState.prompts[id];
        const pr = list?.find((x) => x.id === String(params.tid));
        if (!pr) return notFound(String(params.tid));
        const body = (await request.json()) as TrackedPromptUpdate;
        if (body.clear_overrides) {
            pr.interval = null;
            pr.engines = null;
            pr.samples_per_engine = null;
        }
        for (const [k, v] of Object.entries(body)) {
            if (k === "clear_overrides" || v === undefined) continue;
            if (
                v === null &&
                !["keyword", "subtopic", "interval", "engines", "samples_per_engine"].includes(k)
            )
                continue;
            (pr as unknown as Record<string, unknown>)[k] = v;
        }
        pr.updated_at = now();
        return HttpResponse.json(pr);
    }),
    http.delete("/api/projects/:id/prompts/:tid", ({ params }) => {
        const id = String(params.id);
        const before = mockState.prompts[id]?.length ?? 0;
        mockState.prompts[id] = (mockState.prompts[id] ?? []).filter(
            (x) => x.id !== String(params.tid),
        );
        if ((mockState.prompts[id]?.length ?? 0) === before) return notFound(String(params.tid));
        return new HttpResponse(null, { status: 204 });
    }),

    http.get("/api/projects/:id/results", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(mockState.results[id] ?? []);
    }),
    http.post("/api/projects/:id/run", async ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const body = ((await request.json().catch(() => null)) as RunRequest | null) ?? {
            force: false,
            prompt_ids: [],
            engines: null,
        };
        const existing = mockState.jobs.find(
            (j) =>
                j.project_id === id &&
                (j.state === "queued" || j.state === "running") &&
                JSON.stringify(j.request) === JSON.stringify(body),
        );
        if (existing) return HttpResponse.json(existing, { status: 202 });
        const job: RunJob = {
            id: newId(),
            project_id: id,
            project_name: p.name,
            request: {
                force: body.force ?? false,
                prompt_ids: body.prompt_ids ?? [],
                engines: body.engines ?? null,
            },
            state: "queued",
            position: mockState.jobs.filter((j) => j.state === "queued").length,
            created_at: now(),
            started_at: null,
            finished_at: null,
            progress: {
                phase: "queued",
                message: "",
                checks_done: 0,
                checks_total: 0,
                batches_done: 0,
                batches_total: 0,
                engine_calls: 0,
                percent: 0,
                updated_at: now(),
            },
            outcome: null,
            error: null,
        };
        mockState.jobs.unshift(job);
        return HttpResponse.json(job, { status: 202 });
    }),
    http.get("/api/projects/:id/jobs", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(mockState.jobs.filter((j) => j.project_id === id));
    }),
    http.get("/api/jobs", ({ request }) => {
        const active = new URL(request.url).searchParams.get("active") === "true";
        const list = active
            ? mockState.jobs.filter((j) => j.state === "queued" || j.state === "running")
            : mockState.jobs;
        return HttpResponse.json(list);
    }),
    http.get("/api/jobs/:jobId", ({ params }) => {
        const job = mockState.jobs.find((j) => j.id === String(params.jobId));
        if (!job) return notFound(String(params.jobId));
        return HttpResponse.json(advance(job));
    }),
    http.get("/api/projects/:id/runs", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(mockState.runs[id] ?? []);
    }),
    http.get("/api/projects/:id/crawls", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(mockState.crawls[id] ?? []);
    }),
    http.post("/api/projects/:id/consolidate", async ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const crawls = mockState.crawls[id] ?? [];
        if (!crawls.length) {
            return HttpResponse.json(
                { detail: "No crawl of this project has been recorded yet." },
                { status: 400 },
            );
        }
        const body =
            ((await request.json().catch(() => null)) as {
                window_runs?: number | null;
                note?: string;
            } | null) ?? {};
        const window = body.window_runs ?? p.consolidation_runs;
        const used = crawls.slice(-window);
        const c: Consolidation = {
            id: newId(),
            project_id: id,
            consolidated_at: now(),
            window_runs: window,
            project_run_ids: used.map((x) => x.id),
            run_ids: used.flatMap((x) => x.run_ids),
            first_run_at: used[0]?.started_at ?? null,
            last_run_at: used[used.length - 1]?.finished_at ?? null,
            prompts: (mockState.results[id] ?? []).length,
            trigger: "manual",
            note: body.note ?? "",
            positions_count: 0,
        };
        const positions = buildPositions(id, c);
        c.positions_count = positions.length;
        const history = [c, ...(mockState.consolidations[id] ?? [])];
        mockState.consolidations[id] = history;
        mockState.positions[id] = { consolidation: c, positions, history, runs_since_last: 0 };
        return HttpResponse.json(c);
    }),
    http.get("/api/projects/:id/positions", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const cid = new URL(request.url).searchParams.get("consolidation_id");
        const view = mockState.positions[id] ?? {
            consolidation: null,
            positions: [],
            history: [],
            runs_since_last: 0,
        };
        if (cid && view.consolidation && view.consolidation.id !== cid) {
            const c = view.history.find((x) => x.id === cid);
            if (!c) return notFound(cid);
            return HttpResponse.json({
                ...view,
                consolidation: c,
                positions: buildPositions(id, c),
            });
        }
        return HttpResponse.json(view);
    }),
    http.get("/api/costs", ({ request }) => {
        const url = new URL(request.url);
        const pid = url.searchParams.get("project_id");
        const exclude = url.searchParams.get("exclude_source");
        // Fixtures predate the attribution fields; the server defaults are applied here.
        const report: CostReport = {
            attribution: "all",
            unattributed_calls: 0,
            unattributed_actual_usd: 0,
            ...clone(pid ? costsProjectFixture : costsFixture),
        };
        if (exclude) delete report.by_source[exclude];
        return HttpResponse.json(report);
    }),
    http.get("/api/projects/:id/export", ({ params }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        return HttpResponse.json({ project: p, prompts: mockState.prompts[id] ?? [] });
    }),
    http.get("/reports/prompt-atlas-data.json", ({ request }) => {
        const lob = new URL(request.url).searchParams.get("lob");
        const data = atlasFixture as unknown as AtlasDataset;
        if (!lob) return HttpResponse.json(data);
        const prompts = data.prompts.filter((p) => p.lob === lob);
        const ids = new Set(prompts.map((p) => p.prompt_id));
        return HttpResponse.json({
            ...data,
            meta: { ...data.meta, lob },
            prompts,
            snapshots: data.snapshots.filter((s) => ids.has(s.prompt_id)),
            runs: data.runs.filter((r) => r.lob === lob),
        });
    }),
];

/** Reports and alerting (ADR 0024): generation resolves immediately here. */
function alertsFor(id: string) {
    return (mockState.alerts[id] ??= {
        project_id: id,
        enabled: false,
        slack_configured: false,
        slack_hint: null,
        email_count: 0,
        email_hints: [],
        rules: ["citation_drop"],
        updated_at: null,
        webhook: null,
        emails: [],
    });
}

/** The stored destination minus its secret and its addresses, as the API returns it. */
function publicView(
    row: AlertDestinationView & { webhook: string | null; emails: string[] },
): AlertDestinationView {
    return {
        project_id: row.project_id,
        enabled: row.enabled,
        slack_configured: row.slack_configured,
        slack_hint: row.slack_hint,
        email_count: row.email_count,
        email_hints: row.email_hints,
        rules: row.rules,
        updated_at: row.updated_at,
    };
}

const maskAddress = (address: string): string => {
    const [local, domain] = address.split("@");
    return domain ? `${local?.slice(0, 1) ?? ""}***@${domain}` : "***";
};

/** Crawler logs (ADR 0022): the catalogue, the view, an import and a delete. */
/** Stability per pair and the next crawl's plan; `?policy=` simulates another policy. */
export const samplingHandlers = [
    http.get("/api/projects/:id/sampling", ({ params, request }) => {
        const id = String(params.id);
        const found = project(id);
        if (!found) return notFound(id);
        const policy = new URL(request.url).searchParams.get("policy") as SamplingPolicy | null;
        return HttpResponse.json(buildSampling(found, mockState.prompts[id] ?? [], policy));
    }),
];

/** The overview is stored for the first project; any other answers as one with no run. */
export const visibilityHandlers = [
    http.get("/api/projects/:id/visibility", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const period = query.get("period") ?? "latest";
        const engines = query.getAll("engine");
        const view = clone(visibilityFixture as unknown as VisibilityOverview);
        if (id !== PROJECT_ID) {
            return HttpResponse.json({
                ...view,
                scope: { ...view.scope, runs: [], engines: [], prompts: 0, pairs: 0, answers: 0 },
                notes: ["No run has been recorded for this line of business yet."],
            });
        }
        if (period !== "latest") view.scope.period = period;
        if (engines.length > 0) {
            view.scope.engines = engines;
            view.platforms = view.platforms.filter((row) => engines.includes(row.engine));
        }
        mockState.visibilityCalls.push({ period, engines });
        return HttpResponse.json(view);
    }),
];

/** The comparison is stored for the first project; any other has nothing to compare. */
export const brandHandlers = [
    http.get("/api/projects/:id/brand-performance", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const view = clone(brandFixture as unknown as BrandPerformance);
        if (id !== PROJECT_ID) {
            return HttpResponse.json({
                ...view,
                scope: { ...view.scope, runs: [], engines: [], prompts: 0, answers: 0 },
                brands: [],
                questions: [],
                topics: [],
                domains: [],
                pages: [],
                platform_links: [],
                notes: ["No stored answer matches this period and these filters."],
            });
        }
        mockState.brandCalls.push({
            period: query.get("period") ?? "latest",
            from: query.get("from"),
            to: query.get("to"),
            engines: query.getAll("engine"),
            topic: query.get("topic"),
            names: query.get("names"),
        });
        return HttpResponse.json(view);
    }),
    http.get("/api/projects/:id/brand-performance/sentiment", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const view = clone(brandSentimentFixture as unknown as BrandSentimentView);
        if (id !== PROJECT_ID) {
            return HttpResponse.json({
                ...view,
                scope: { ...view.scope, runs: [], engines: [], prompts: 0, answers: 0 },
                brands: [],
                not_scored: [],
                platforms: [],
                topics: [],
                phrases: [],
                sources: [],
                sentences: [],
                total_sentences: 0,
                notes: ["No stored answer matches this period and these filters."],
            } satisfies BrandSentimentView);
        }
        mockState.brandSentimentCalls.push({
            period: query.get("period") ?? "latest",
            engines: query.getAll("engine"),
            topic: query.get("topic"),
            names: query.get("names"),
        });
        return HttpResponse.json(view);
    }),
    /**
     * Six weeks for the first project, one of them with no run. Asked by
     * month, the same answers fall in two months. Any other project has
     * nothing stored.
     */
    http.get("/api/projects/:id/brand-performance/trend", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const view = clone(brandTrendFixture as unknown as BrandTrend);
        const grain = query.get("grain") === "month" ? "month" : "week";
        const matched = query.get("matched") === "true";
        const scope = { ...view.scope, grain, matched } as BrandTrend["scope"];
        if (id !== PROJECT_ID) {
            return HttpResponse.json({
                scope: { ...scope, engines: [], topics: [], answers: 0, prompts: 0 },
                points: [],
                brands: [],
                changes: [],
                notes: ["No stored answer matches these dates and filters."],
            } satisfies BrandTrend);
        }
        mockState.brandTrendCalls.push({
            grain,
            matched,
            from: query.get("from"),
            to: query.get("to"),
            engines: query.getAll("engine"),
            topic: query.get("topic"),
            names: query.get("names"),
        });
        const notes = matched
            ? [
                  view.notes[0]!,
                  "Same questions only: 4 questions were asked in every period shown; 2 others are left out of every point.",
              ]
            : view.notes;
        if (grain === "week") return HttpResponse.json({ ...view, scope, notes });
        // Weeks 35 and 37 stand in for August and September.
        const months = [
            { at: 3, key: "2026-08", start: "2026-08-01", end: "2026-08-31" },
            { at: 5, key: "2026-09", start: "2026-09-01", end: "2026-09-30" },
        ];
        return HttpResponse.json({
            scope,
            points: months.map(({ at, ...month }) => ({ ...view.points[at]!, ...month })),
            brands: view.brands.map((b) => ({
                ...b,
                points: months.map(({ at }) => b.points[at]!),
            })),
            changes: [{ ...view.changes[0]!, index: 1 }],
            notes: notes.slice(1),
        } satisfies BrandTrend);
    }),
    /**
     * Four themes for the first project: one approved, two not reviewed, one
     * dismissed. Asked about a rival, the quotes are left out. Any other
     * project has no theme, as before a pass.
     */
    http.get("/api/projects/:id/brand-performance/themes", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const base = clone(brandThemesFixture as unknown as BrandThemes);
        const view = mockState.brandThemes[id];
        if (!view) {
            return HttpResponse.json({
                ...base,
                scope:
                    id === PROJECT_ID
                        ? base.scope
                        : { ...base.scope, runs: [], engines: [], prompts: 0, answers: 0 },
                built: false,
                themes: [],
                coverage:
                    id === PROJECT_ID
                        ? {
                              ...base.coverage,
                              in_themes: 0,
                              sorted: 0,
                              dismissed: 0,
                              no_theme: 0,
                              unsorted: base.coverage.phrases,
                          }
                        : {
                              sentences: 0,
                              with_phrases: 0,
                              in_themes: 0,
                              phrases: 0,
                              sorted: 0,
                              dismissed: 0,
                              no_theme: 0,
                              unsorted: 0,
                          },
                notes:
                    id === PROJECT_ID
                        ? [
                              "Themes have not been built for this project. Building them is a paid step an owner starts from the command line, and it prints its price first.",
                          ]
                        : ["No stored answer matches this period and these filters."],
            } satisfies BrandThemes);
        }
        const brand = query.get("brand");
        mockState.brandThemeCalls.push({
            period: query.get("period") ?? "latest",
            from: query.get("from"),
            to: query.get("to"),
            engines: query.getAll("engine"),
            topic: query.get("topic"),
            names: query.get("names"),
            brand,
        });
        if (!brand || brand === view.brands[0]) return HttpResponse.json(clone(view));
        return HttpResponse.json({
            ...clone(view),
            quotes_for: brand,
            themes: view.themes.map((t) => ({ ...t, quotes: [] })),
        } satisfies BrandThemes);
    }),
    http.put("/api/projects/:id/brand-performance/themes/:key", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const key = String(params.key);
        const view = mockState.brandThemes[id];
        const theme = view?.themes.find((t) => t.theme_key === key);
        if (!view || !theme) return notFound(key);
        const body = (await request.json()) as ThemeRuling;
        mockState.themeRulings.push({ themeKey: key, body });
        if (body.label != null && !/^[\p{L}\p{N} &/'+-]{2,40}$/u.test(body.label.trim())) {
            return HttpResponse.json(
                {
                    detail: "A theme name is 2 to 40 letters, digits or spaces, and is not the name of a tracked brand.",
                },
                { status: 400 },
            );
        }
        let kept = theme;
        if (body.merge_into != null) {
            const into = view.themes.find((t) => t.theme_key === body.merge_into);
            if (!into) return notFound(body.merge_into);
            into.phrases += theme.phrases;
            view.themes = view.themes.filter((t) => t !== theme);
            kept = into;
        } else {
            if (body.status != null) theme.status = body.status;
            if (body.label != null) theme.label = body.label.trim();
        }
        return HttpResponse.json({
            project_id: id,
            theme_key: kept.theme_key,
            label: kept.label,
            proposed_label: kept.label,
            status: kept.status,
            model: "mock",
            rubric_version: "mock",
            cost_usd: 0,
            created_at: "2026-09-14T09:00:00Z",
            decided_by: body.decided_by ?? "",
            decided_at: "2026-09-15T09:00:00Z",
        } satisfies BrandTheme);
    }),
    /**
     * Seven gaps and five cards for the first project: one approved, three not
     * reviewed (one written before the latest answers, one about a gap no longer
     * listed) and one dismissed. With a filter on, the cards are left out. Any
     * other project has nothing stored.
     */
    http.get("/api/projects/:id/brand-performance/advice", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const query = new URL(request.url).searchParams;
        const base = clone(brandAdviceFixture as unknown as BrandAdvice);
        if (id !== PROJECT_ID) {
            return HttpResponse.json({
                scope: { ...base.scope, runs: [], engines: [], prompts: 0, answers: 0 },
                filtered: false,
                scope_hash: "",
                priorities: [],
                cards: [],
                notes: ["No stored answer matches this period and these filters."],
            } satisfies BrandAdvice);
        }
        const call = {
            period: query.get("period") ?? "latest",
            from: query.get("from"),
            to: query.get("to"),
            engines: query.getAll("engine"),
            topic: query.get("topic"),
            names: query.get("names"),
        };
        mockState.brandAdviceCalls.push(call);
        const unreviewed = base.notes[0]!;
        if (call.engines.length > 0 || call.topic !== null || call.names !== null) {
            return HttpResponse.json({
                ...base,
                filtered: true,
                cards: [],
                notes: [
                    unreviewed,
                    "Advice is written for a whole period, so it is left out while a filter is on. The priorities follow the filters.",
                ],
            } satisfies BrandAdvice);
        }
        const view = mockState.brandAdvice[id];
        if (!view) {
            return HttpResponse.json({
                ...base,
                cards: [],
                notes: [
                    unreviewed,
                    "No advice has been written for this period. Writing it is a paid step an owner starts from the command line, and it prints its price first.",
                ],
            } satisfies BrandAdvice);
        }
        return HttpResponse.json(clone(view));
    }),
    http.put("/api/projects/:id/brand-performance/advice/:advice", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const adviceId = String(params.advice);
        const card = mockState.brandAdvice[id]?.cards.find((c) => c.advice_id === adviceId);
        if (!card) return notFound(adviceId);
        const body = (await request.json()) as AdviceRuling;
        mockState.adviceRulings.push({ adviceId, body });
        card.status = body.status;
        card.decided_by = body.decided_by ?? "";
        card.decided_at = "2026-09-15T09:00:00Z";
        return HttpResponse.json(clone(card));
    }),
];

export const crawlerHandlers = [
    http.get("/api/crawler-logs/bots", () =>
        HttpResponse.json(crawlerBotsFixture as unknown as BotSpecOut[]),
    ),
    http.get("/api/projects/:id/crawler-logs", ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const view = mockState.crawlerLogs[id];
        const days = Number(new URL(request.url).searchParams.get("days") ?? 30);
        if (!view) {
            return HttpResponse.json({
                days,
                since: "",
                until: "",
                covered_days: 0,
                by_bot: [],
                daily: [],
                pages: [],
                stealth: {},
                fetched_not_cited: [],
                imports: [],
                ranges: { fetched_at: null, vendors: {} },
            } satisfies CrawlerLogView);
        }
        return HttpResponse.json({ ...view, days });
    }),
    http.post("/api/projects/:id/crawler-logs/import", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const type = request.headers.get("content-type") ?? "";
        let lines = 0;
        let note = "";
        if (type.includes("application/json")) {
            const body = (await request.json()) as { text: string; note?: string };
            lines = body.text.split("\n").filter(Boolean).length;
            note = body.note ?? "";
        } else {
            lines = (await request.text()).split("\n").filter(Boolean).length;
        }
        if (!lines) {
            return HttpResponse.json(
                { detail: "No line in this file could be parsed as an access log." },
                { status: 400 },
            );
        }
        const view = mockState.crawlerLogs[id];
        const record = {
            id: newId(),
            imported_at: now(),
            format: "combined",
            lines,
            parsed: lines,
            matched: lines,
            span_from: "2026-08-26",
            span_to: "2026-09-24",
            verification_basis: "remote_addr",
            sampled: false,
            note,
            purged_at: null,
            overlaps: [],
        };
        if (view) view.imports = [record, ...view.imports];
        return HttpResponse.json({
            import_id: record.id,
            format: "combined",
            lines,
            parsed: lines,
            unparsed: 0,
            duplicate_lines: 0,
            matched: lines,
            hits: lines,
            verified_hits: Math.round(lines * 0.8),
            stealth_hits: 0,
            hosts_skipped: 0,
            no_host: 0,
            methods_skipped: 0,
            sensitive_dropped: 0,
            keys_truncated: false,
            span_from: "2026-08-26",
            span_to: "2026-09-24",
            verification_basis: "remote_addr",
            sampled: false,
            overlaps: [],
            stored: "Stored as per-day counts per crawler and page. No address and no log line is kept.",
        } satisfies CrawlerImportResult);
    }),
    http.delete("/api/projects/:id/crawler-logs/imports/:importId", ({ params }) => {
        const id = String(params.id);
        const view = mockState.crawlerLogs[id];
        const before = view?.imports.length ?? 0;
        if (view) view.imports = view.imports.filter((i) => i.id !== String(params.importId));
        if (!view || before === view.imports.length) return notFound(String(params.importId));
        return new HttpResponse(null, { status: 204 });
    }),
];

/**
 * A finished workbook row, exactly as the API returns one.
 *
 * Exported so a test can show the same row mid-build without hand-writing
 * thirty fields that would drift from the real shape.
 */
export function makeWorkbookRecord(id: string, body: WorkbookRequest): ReportRecord {
    const p = project(id)!;
    const runs = body.run_ids?.length ?? 0;
    const pooled = runs > 1;
    return {
        id: newId(),
        project_id: id,
        kind: "workbook",
        state: "done",
        workbook: {
            run_ids: body.run_ids ?? [],
            on_date: body.on_date ?? null,
            date_from: body.date_from ?? null,
            date_to: body.date_to ?? null,
            market: body.market ?? "Report",
            title: body.title ?? null,
            include_summary: body.include_summary ?? true,
            include_gap_analysis: body.include_gap_analysis ?? true,
            include_sentiment: body.include_sentiment ?? true,
            collapse_identical: body.collapse_identical ?? true,
            formats: body.formats ?? ["xlsx"],
            extra_media_domains: body.extra_media_domains ?? [],
        },
        request: {
            consolidation_id: null,
            title: null,
            narrative: true,
            include_actions: true,
            include_sentiment: true,
            include_pages: true,
            email_to: [],
        },
        rows: 300,
        flagged_rows: 38,
        runs_in_scope: Math.max(runs, 1),
        answers_in_scope: pooled ? 596 : 300,
        pooled,
        percent: 100,
        step: "Ready",
        brand: p.brand,
        title: body.title || `${body.market ?? "Report"} data workbook — 30 Nov 2026`,
        created_at: now(),
        started_at: now(),
        finished_at: now(),
        file_name: "workbook.xlsx",
        size_bytes: 833_000,
        pages: null,
        narrative_source: null,
        narrative_model: null,
        spend_usd: 0,
        window_label: pooled ? "2 crawls, 30 Nov 2026" : "1 crawl, 30 Nov 2026",
        emailed_to: 0,
        error: null,
        purged_at: null,
    };
}

export const reportHandlers = [
    http.get("/api/projects/:id/reports", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json((mockState.reports[id] ?? []) satisfies ReportRecord[]);
    }),
    http.post("/api/projects/:id/reports", async ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const body = (await request.json()) as ReportRequest;
        const recipients = body.email_to ?? [];
        const record: ReportRecord = {
            id: newId(),
            project_id: id,
            kind: "pdf",
            state: "done",
            workbook: null,
            rows: null,
            flagged_rows: null,
            runs_in_scope: 6,
            answers_in_scope: 540,
            pooled: false,
            percent: 100,
            step: "Ready",
            request: {
                consolidation_id: body.consolidation_id ?? null,
                title: body.title ?? null,
                narrative: body.narrative ?? true,
                include_actions: body.include_actions ?? true,
                include_sentiment: body.include_sentiment ?? true,
                include_pages: body.include_pages ?? true,
                email_to: recipients,
            },
            brand: p.brand,
            title: body.title || "AI visibility report — September 2026",
            created_at: now(),
            started_at: now(),
            finished_at: now(),
            file_name: "report.pdf",
            size_bytes: 148_000,
            pages: 4,
            narrative_source: body.narrative === false ? "template" : "model",
            narrative_model: body.narrative === false ? null : "claude-sonnet-5",
            spend_usd: body.narrative === false ? 0 : 0.02,
            window_label: "1-14 Sep 2026 · 6 crawl(s)",
            emailed_to: recipients.length,
            error: null,
            purged_at: null,
        };
        (mockState.reports[id] ??= []).unshift(record);
        return HttpResponse.json(record, { status: 202 });
    }),
    http.post("/api/projects/:id/workbooks", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const record = makeWorkbookRecord(id, (await request.json()) as WorkbookRequest);
        (mockState.reports[id] ??= []).unshift(record);
        return HttpResponse.json(record, { status: 202 });
    }),
    http.get("/api/projects/:id/reports/:reportId", ({ params }) => {
        const rows = mockState.reports[String(params.id)] ?? [];
        const row = rows.find((r) => r.id === String(params.reportId));
        return row ? HttpResponse.json(row) : notFound(String(params.reportId));
    }),
    http.get("/api/projects/:id/reports/:reportId/download", () =>
        HttpResponse.arrayBuffer(new TextEncoder().encode("%PDF-1.4 mock").buffer, {
            headers: { "Content-Type": "application/pdf" },
        }),
    ),
    http.delete("/api/projects/:id/reports/:reportId", ({ params }) => {
        const id = String(params.id);
        mockState.reports[id] = (mockState.reports[id] ?? []).filter(
            (r) => r.id !== String(params.reportId),
        );
        return new HttpResponse(null, { status: 204 });
    }),
    http.post("/api/projects/:id/branding/logo", async ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const body = await request.arrayBuffer();
        if (body.byteLength === 0) {
            return HttpResponse.json(
                { detail: "Logo must be a PNG or JPEG image." },
                { status: 400 },
            );
        }
        const logoId = `${newId()}.png`;
        p.brand = { ...p.brand, logo_id: logoId };
        return HttpResponse.json({ logo_id: logoId });
    }),
    http.get("/api/projects/:id/alerts", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json(publicView(alertsFor(id)));
    }),
    http.put("/api/projects/:id/alerts", async ({ params, request }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        const body = (await request.json()) as AlertDestinationUpdate;
        const current = alertsFor(id);
        if (body.slack_webhook !== undefined && body.slack_webhook !== null) {
            const value = body.slack_webhook.trim();
            if (value && !value.startsWith("https://hooks.slack.com/services/")) {
                return HttpResponse.json(
                    {
                        detail: "Slack destination must be an https://hooks.slack.com/services/... URL.",
                    },
                    { status: 400 },
                );
            }
            current.webhook = value || null;
            current.slack_configured = !!value;
            current.slack_hint = value ? `hooks.slack.com/services/${value.slice(34, 38)}…` : null;
        }
        if (body.email_to) {
            current.emails = body.email_to;
            current.email_count = body.email_to.length;
            current.email_hints = body.email_to.map(maskAddress);
        }
        if (body.rules) current.rules = body.rules;
        if (body.enabled !== undefined && body.enabled !== null) {
            if (body.enabled && !current.webhook && !current.emails.length) {
                return HttpResponse.json(
                    {
                        detail: "Add a Slack webhook or at least one email recipient before enabling alerts.",
                    },
                    { status: 400 },
                );
            }
            current.enabled = body.enabled;
        }
        current.updated_at = now();
        return HttpResponse.json(publicView(current));
    }),
    http.get("/api/projects/:id/alerts/history", ({ params }) => {
        const id = String(params.id);
        if (!project(id)) return notFound(id);
        return HttpResponse.json((mockState.alertEvents[id] ?? []) satisfies AlertRecord[]);
    }),
];

/** Insight routes, derived deterministically from the stored results (see insights.ts). */
export const plannedHandlers = [
    http.get("/api/projects/:id/insights", async ({ params }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        await delay(30);
        const insights = buildInsights(
            p,
            mockState.results[id] ?? [],
            mockState.positions[id] ?? null,
            mockState.crawls[id] ?? [],
        );
        const overrides = mockState.actions[id] ?? {};
        insights.actions = insights.actions.map((a) => applyUpdate(a, overrides[a.id]));
        return HttpResponse.json(insights satisfies Insights);
    }),
    http.put("/api/projects/:id/actions/:actionId", async ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const body = (await request.json()) as ActionUpdate;
        const insights = buildInsights(
            p,
            mockState.results[id] ?? [],
            mockState.positions[id] ?? null,
            mockState.crawls[id] ?? [],
        );
        const action = insights.actions.find((a) => a.id === String(params.actionId));
        if (!action) return notFound(String(params.actionId));
        const bucket = (mockState.actions[id] ??= {});
        bucket[action.id] = { ...(bucket[action.id] ?? {}), ...body };
        const merged = applyUpdate(action, bucket[action.id]);
        return HttpResponse.json(merged);
    }),
    http.get("/api/projects/:id/samples", ({ params, request }) => {
        const id = String(params.id);
        const p = project(id);
        if (!p) return notFound(id);
        const q = new URL(request.url).searchParams;
        const promptId = q.get("prompt_id") ?? "";
        const engine = (q.get("engine") ?? "") as Engine;
        const samples: AnswerSample[] = buildSamples(
            p,
            mockState.results[id] ?? [],
            promptId,
            engine,
        );
        return HttpResponse.json(samples);
    }),
];

/** First in the list: MSW tries handlers in order and a guard that returns nothing falls through. */
const guardHandlers = [
    http.all("/api/projects/:id", ownerOnly),
    http.all("/api/projects/:id/*", ownerOnly),
];

export const handlers = [
    http.post("/api/export", ({ request }) => {
        const format = new URL(request.url).searchParams.get("format") ?? "pdf";
        return new HttpResponse("file", {
            headers: { "Content-Disposition": `attachment; filename="export.${format}"` },
        });
    }),
    ...guardHandlers,
    ...liveHandlers,
    ...reportHandlers,
    ...crawlerHandlers,
    ...visibilityHandlers,
    ...brandHandlers,
    ...samplingHandlers,
    ...plannedHandlers,
];

/** Status may be null in an update body; the card keeps its current value then. */
function applyUpdate(action: ActionCard, update: ActionUpdate | undefined): ActionCard {
    if (!update) return action;
    return {
        ...action,
        status: update.status ?? action.status,
        owner: update.owner === undefined ? action.owner : update.owner,
        note: update.note === undefined ? action.note : update.note,
    };
}

function makePrompt(
    projectId: string,
    body: Partial<TrackedPromptCreate> & { prompt_text: string },
): TrackedPrompt {
    return Object.assign(
        {
            keyword: null,
            subtopic: null,
            important: false,
            enabled: true,
            interval: null,
            engines: null,
            samples_per_engine: null,
        },
        body,
        {
            id: newId(),
            project_id: projectId,
            prompt_id: newId().padEnd(16, "0").slice(0, 16),
            created_at: now(),
            updated_at: now(),
        },
    ) as TrackedPrompt;
}

/** Consolidated positions computed from the latest snapshots (one crawl in the mock). */
function buildPositions(projectId: string, c: Consolidation): PositionsView["positions"] {
    const out: PositionsView["positions"] = [];
    for (const r of mockState.results[projectId] ?? []) {
        for (const [engine, sn] of Object.entries(r.snapshots)) {
            if (!sn) continue;
            const ok = sn.samples - sn.failed_samples;
            const dist: Record<string, number> = {};
            if (sn.client_best_rank) dist[String(sn.client_best_rank)] = sn.client_cited_samples;
            if (ok - sn.client_cited_samples > 0) dist["not cited"] = ok - sn.client_cited_samples;
            const share: Record<string, number> = {};
            sn.cited_domains.forEach((d, i) => {
                share[d] = Math.max(0.1, 1 - i * 0.15);
            });
            out.push({
                prompt_id: r.prompt.prompt_id,
                engine: engine as Engine,
                runs: c.run_ids.length || 1,
                first_run_at: c.first_run_at ?? sn.captured_at,
                last_run_at: c.last_run_at ?? sn.captured_at,
                samples: sn.samples,
                failed_samples: sn.failed_samples,
                cited_samples: sn.client_cited_samples,
                citation_rate: sn.client_citation_rate,
                citation_rate_low: wilson(sn.client_cited_samples, ok)?.[0] ?? null,
                citation_rate_high: wilson(sn.client_cited_samples, ok)?.[1] ?? null,
                cited: sn.client_cited,
                mention_samples: Math.round(sn.mention_rate * ok),
                mention_rate: sn.mention_rate,
                mention_rate_low: wilson(Math.round(sn.mention_rate * ok), ok)?.[0] ?? null,
                mention_rate_high: wilson(Math.round(sn.mention_rate * ok), ok)?.[1] ?? null,
                mentioned: sn.mention_rate >= 0.5,
                best_rank: sn.client_best_rank,
                mean_rank: sn.client_mean_rank,
                rank_distribution: dist,
                cited_domain_share: share,
                competitor_citations: sn.competitor_citations,
                organic_prompt_best: r.organic_prompt?.client_position ?? null,
                organic_prompt_mean: r.organic_prompt?.client_position ?? null,
                organic_keyword_best: r.organic_keyword?.client_position ?? null,
                organic_keyword_mean: r.organic_keyword?.client_position ?? null,
            });
        }
    }
    return out;
}
