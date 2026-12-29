/**
 * The derivations behind the Crawler logs, Costs, Prompts, Runs, Actions,
 * Atlas, Trends and Battleground dashboards (ADR 0036). Each test pins a rule
 * a chart depends on: parts that must add up, things that must not be drawn
 * as zero, and orders that must not follow rank.
 */
import atlas from "@/mocks/fixtures/atlas.json";
import type {
    ActionCard,
    AtlasDataset,
    BotSummary,
    ConsolidatedPosition,
    CrawlerLogView,
    DayCost,
    FunnelPage,
    PositionsView,
    PromptResult,
    RunRow,
    SamplingDecision,
    SamplingSummary,
    VendorCost,
} from "@/api/endpoints";
import { actionStates, actionsByType, runSeries, topOpenActions } from "./activityCharts";
import { AtlasIndex, shareOfVoice, type DomainShare } from "./atlas";
import {
    citedMembership,
    domainOnEngine,
    peakShare,
    roleFlow,
    topCitedDomains,
} from "./atlasCharts";
import {
    OTHER_VENDORS,
    callOutcomes,
    dailySpend,
    namedVendors,
    orderVendors,
    vendorShares,
} from "./costCharts";
import {
    CITED,
    OTHER_BOTS,
    READ,
    UNKNOWN_PURPOSE,
    dailyByBot,
    dailyByPurpose,
    pageFunnel,
    purposeTotals,
    readAndCited,
} from "./crawlerCharts";
import { buildMatrix, type CellKind, type CellView } from "./matrix";
import { cellKinds, cellMovement, platformStates, topicCell } from "./matrixCharts";
import {
    UNCLASSIFIED,
    callPlan,
    intentStageGrid,
    stabilityCounts,
    unsettledPairs,
    verdictCounts,
} from "./promptCharts";
import type { PromptRowView } from "./promptView";
import { breadthShare, promptBand, runFrame, windowFrame } from "./trendCharts";
import { perRunSeries, runPoints } from "./trends";

type Day = NonNullable<CrawlerLogView["daily"]>[number];

const bot = (name: string, purpose: string, hits: number): BotSummary =>
    ({ bot: name, purpose, hits }) as BotSummary;
const day = (d: string, by_bot: Record<string, number>, covered = true): Day =>
    ({ day: d, covered, by_bot }) as Day;
const page = (over: Partial<FunnelPage>): FunnelPage =>
    ({ is_asset: false, ok_fetches: 1, match: "none", consulted: 0, ...over }) as FunnelPage;

describe("crawler log figures", () => {
    const bots = [
        bot("GPTBot", "training", 30),
        bot("OAI-SearchBot", "index", 50),
        bot("ChatGPT-User", "live_fetch", 5),
        bot("QuietBot", "index", 0),
    ];

    it("splits each day by purpose in the fixed order and keeps an unknown crawler apart", () => {
        const split = dailyByPurpose(
            [
                day("2026-09-01", { GPTBot: 3, "OAI-SearchBot": 4, Stranger: 2 }),
                day("2026-09-02", {}, false),
            ],
            bots,
        );
        expect(split.keys).toEqual(["index", "training", UNKNOWN_PURPOSE]);
        expect(split.points[0]!.values).toEqual({ training: 3, index: 4, [UNKNOWN_PURPOSE]: 2 });
        // A day no log covers stays marked, with nothing counted for it.
        expect(split.points[1]).toEqual({ day: "2026-09-02", covered: false, values: {} });
    });

    it("names the busiest crawlers and folds the rest into one series", () => {
        const split = dailyByBot(
            [day("2026-09-01", { GPTBot: 3, "OAI-SearchBot": 4, "ChatGPT-User": 1 })],
            bots,
            2,
        );
        expect(split.keys).toEqual(["OAI-SearchBot", "GPTBot", OTHER_BOTS]);
        expect(split.points[0]!.values[OTHER_BOTS]).toBe(1);
        // Nothing left over: no "other" series to explain.
        expect(dailyByBot([day("2026-09-01", { GPTBot: 3 })], bots, 2).keys).toEqual([
            "OAI-SearchBot",
            "GPTBot",
        ]);
    });

    it("adds the purposes up to every fetch and drops one with none", () => {
        const totals = purposeTotals(bots);
        expect(totals.map((t) => t.purpose)).toEqual(["index", "live_fetch", "training"]);
        expect(totals.reduce((sum, t) => sum + t.hits, 0)).toBe(85);
        expect(totals[0]).toEqual({ purpose: "index", hits: 50, bots: 2 });
    });

    it("narrows the funnel a stage at a time and leaves assets out", () => {
        const pages = [
            page({ match: "exact" }),
            page({ match: "near" }),
            page({ match: "none" }),
            page({ ok_fetches: 0, match: "exact" }), // never served: cannot count as cited
            page({ is_asset: true, match: "exact" }),
        ];
        expect(pageFunnel(pages)).toMatchObject({ fetched: 4, served: 3, cited: 2 });
    });

    it("counts read, cited and both without double counting", () => {
        const { overlap, reported } = readAndCited([
            page({ consulted: 2, match: "exact" }),
            page({ consulted: 1 }),
            page({ match: "near" }),
            page({}),
            page({ is_asset: true, consulted: 9, match: "exact" }),
        ]);
        expect(reported).toBe(true);
        expect(overlap.total).toBe(4);
        expect(overlap.none).toBe(1);
        expect(overlap.perSet).toEqual({ [READ]: 2, [CITED]: 2 });
        expect(overlap.combos.reduce((sum, c) => sum + c.count, 0) + overlap.none).toBe(4);
        // No platform reported what it read: "not read" was never measured.
        expect(readAndCited([page({ match: "exact", consulted: null })]).reported).toBe(false);
    });
});

const vendor = (name: string, actual: number, calls = 10, over: Partial<VendorCost> = {}) =>
    ({
        vendor: name,
        actual_usd: actual,
        calls,
        ok: calls,
        errors: 0,
        refused: 0,
        ...over,
    }) as VendorCost;

describe("cost figures", () => {
    const vendors = [
        vendor("semrush", 0.4),
        vendor("openai", 0.2),
        vendor("zeta", 0.05),
        vendor("perplexity", 0.1),
        vendor("gemini", 0, 0),
    ];

    it("keeps a vendor in its fixed slot whatever it spent", () => {
        expect(orderVendors(["semrush", "zeta", "openai"])).toEqual(["openai", "semrush", "zeta"]);
        // The two biggest spenders are named, in slot order, not in spend order.
        expect(namedVendors(vendors, 2)).toEqual(["openai", "semrush"]);
    });

    it("folds the smaller spenders into one part so the shares add up", () => {
        const shares = vendorShares(vendors, 2);
        expect(shares.map((s) => s.key)).toEqual(["openai", "semrush", OTHER_VENDORS]);
        expect(shares.reduce((sum, s) => sum + s.actual, 0)).toBeCloseTo(0.75);
        expect(shares[2]!.calls).toBe(20);
        // A vendor that spent nothing is not a slice, named or folded.
        expect(vendorShares([vendor("gemini", 0)])).toEqual([]);
    });

    it("fills the days without a call between the first and the last", () => {
        const daily = [
            {
                day: "2026-09-15",
                calls: 4,
                failed: 1,
                actual_usd: 0.3,
                by_vendor: { openai: 0.2, zeta: 0.1 },
            },
            { day: "2026-09-17", calls: 2, failed: 0, actual_usd: 0.1, by_vendor: { openai: 0.1 } },
        ] as unknown as DayCost[];
        const days = dailySpend(daily, ["openai"]);
        expect(days.map((d) => d.day)).toEqual(["2026-09-15", "2026-09-16", "2026-09-17"]);
        expect(days[0]!.values).toEqual({ openai: 0.2, [OTHER_VENDORS]: 0.1 });
        expect(days[1]).toEqual({ day: "2026-09-16", calls: 0, failed: 0, actual: 0, values: {} });
        expect(dailySpend([], ["openai"])).toEqual([]);
    });

    it("lists only the vendors that were called", () => {
        expect(callOutcomes(vendors).map((v) => v.vendor)).toEqual([
            "openai",
            "perplexity",
            "semrush",
            "zeta",
        ]);
    });
});

const row = (over: Partial<PromptRowView>): PromptRowView =>
    ({ verdict: "unsampled", intent: null, stage: null, ...over }) as PromptRowView;
const decision = (
    engine: string,
    text: string,
    state: string,
    rate: number | null,
    low: number | null,
    high: number | null,
): SamplingDecision =>
    ({
        engine,
        prompt_text: text,
        stability: { state, rate, rate_low: low, rate_high: high },
    }) as unknown as SamplingDecision;

describe("prompt figures", () => {
    it("counts every prompt once, in the reading order", () => {
        const counts = verdictCounts([
            row({ verdict: "linked" }),
            row({ verdict: "absent" }),
            row({ verdict: "absent" }),
            row({}),
        ]);
        expect(counts.map((c) => c.verdict)).toEqual([
            "linked",
            "mentioned",
            "absent",
            "unsampled",
        ]);
        expect(counts.map((c) => c.count)).toEqual([1, 0, 2, 1]);
    });

    it("takes the linked share over sampled prompts, not over all of them", () => {
        const grid = intentStageGrid([
            row({ intent: "COMMERCIAL", stage: "DECISION", verdict: "linked" }),
            row({ intent: "COMMERCIAL", stage: "DECISION", verdict: "absent" }),
            row({ intent: "COMMERCIAL", stage: "DECISION" }),
            row({ verdict: "mentioned" }),
        ]);
        expect(grid.intents).toEqual(["COMMERCIAL", UNCLASSIFIED]);
        expect(grid.cell("COMMERCIAL", "DECISION")).toEqual({ prompts: 3, sampled: 2, linked: 1 });
        expect(grid.cell(UNCLASSIFIED, UNCLASSIFIED)).toEqual({
            prompts: 1,
            sampled: 1,
            linked: 0,
        });
        expect(grid.cell("COMMERCIAL", "AWARENESS").prompts).toBe(0);
    });

    it("counts each pair in one stability state", () => {
        const counts = stabilityCounts([
            decision("PERPLEXITY", "a", "stable", 1, 0.8, 1),
            decision("PERPLEXITY", "b", "volatile", 0.5, 0.2, 0.8),
            decision("GEMINI", "c", "unknown", null, null, null),
        ]);
        expect(counts.map((c) => c.pairs)).toEqual([1, 1, 0, 1]);
    });

    it("keeps only the pairs whose range straddles one half, nearest first", () => {
        const pairs = unsettledPairs([
            decision("PERPLEXITY", "settled", "stable", 0.9, 0.7, 1),
            decision("PERPLEXITY", "far", "volatile", 0.3, 0.1, 0.6),
            decision("PERPLEXITY", "near", "volatile", 0.55, 0.3, 0.8),
            decision("PERPLEXITY", "no range", "unknown", 0.5, null, null),
        ]);
        expect(pairs.map((p) => p.prompt_text)).toEqual(["near", "far"]);
    });

    it("draws the call plan only when the policy changes something", () => {
        const summary = (saved: number, boosted: number) =>
            ({
                calls_baseline: 100,
                calls_saved: saved,
                calls_boosted: boosted,
                calls_planned: 100 - saved + boosted,
            }) as SamplingSummary;
        expect(callPlan(summary(0, 0))).toEqual([]);
        const steps = callPlan(summary(30, 0));
        expect(steps.map((s) => s.key)).toEqual(["baseline", "saved", "planned"]);
        // The changes carry the first total to the last.
        const changes = steps
            .filter((s) => s.kind === "change")
            .reduce((sum, s) => sum + s.value, 0);
        expect(steps[0]!.value + changes).toBe(steps[steps.length - 1]!.value);
    });
});

const action = (over: Partial<ActionCard>): ActionCard =>
    ({
        id: "a",
        type: "content_gap",
        status: "open",
        impact_score: 1,
        title: "t",
        ...over,
    }) as ActionCard;

describe("run and action figures", () => {
    it("orders runs by date and carries a running total of the estimate", () => {
        const runs = [
            {
                run_id: "b",
                started_at: "2026-09-02",
                engine_calls: 10,
                failed_engine_calls: 4,
                estimated_cost_usd: 0.2,
            },
            {
                run_id: "a",
                started_at: "2026-09-01",
                engine_calls: 5,
                failed_engine_calls: 0,
                estimated_cost_usd: 0.1,
            },
        ] as unknown as RunRow[];
        const points = runSeries(runs);
        expect(points.map((p) => p.runId)).toEqual(["a", "b"]);
        expect(points[1]).toMatchObject({ answered: 6, failed: 4, running: 0.3 });
        expect(runSeries(undefined)).toEqual([]);
        expect(runSeries(runs, 1).map((p) => p.runId)).toEqual(["b"]);
    });

    it("ranks only open actions by impact", () => {
        const top = topOpenActions([
            action({ id: "low", impact_score: 2 }),
            action({ id: "done", impact_score: 99, status: "done" }),
            action({ id: "high", impact_score: 8 }),
        ]);
        expect(top.map((a) => a.id)).toEqual(["high", "low"]);
    });

    it("puts every action in exactly one state", () => {
        const actions = [
            action({}),
            action({ status: "done", outcome: "improved" }),
            action({ status: "done", outcome: "regressed" }),
            action({ status: "done", outcome: "pending" }),
            action({ status: "done", outcome: "something new" }),
        ];
        const states = actionStates(actions);
        expect(Object.fromEntries(states.map((s) => [s.state, s.count]))).toEqual({
            open: 1,
            pending: 2,
            improved: 1,
            unchanged: 0,
            regressed: 1,
        });
        expect(states.reduce((sum, s) => sum + s.count, 0)).toBe(actions.length);
    });

    it("groups actions by type with the open ones counted", () => {
        expect(
            actionsByType([
                action({ type: "b" }),
                action({ type: "a" }),
                action({ type: "a", status: "done" }),
            ]),
        ).toEqual([
            { type: "a", total: 2, open: 1 },
            { type: "b", total: 1, open: 1 },
        ]);
    });
});

const index = new AtlasIndex(atlas as unknown as AtlasDataset);
const latestRun = index.runs[index.runs.length - 1]!.run_id;

describe("atlas figures", () => {
    it("groups answered prompts by the platforms that cite the brand", () => {
        const m = citedMembership(index, index.prompts, index.engines, latestRun);
        expect(m.memberships.length + m.unanswered).toBe(index.prompts.length);
        const citedAny = index.prompts.filter((p) =>
            index.engines.some((e) => index.latest(p.prompt_id, e, latestRun)?.client_cited),
        ).length;
        expect(m.memberships.filter((set) => set.length > 0).length).toBe(citedAny);
        // A platform nobody crawled answers nothing: every prompt is unanswered, none "uncited".
        const none = citedMembership(index, index.prompts, ["COPILOT"], latestRun);
        expect(none).toEqual({ memberships: [], unanswered: index.prompts.length });
    });

    it("lists the brand's sites first and never a site nobody cites", () => {
        const share = (domain: string, role: DomainShare["role"], count: number): DomainShare => ({
            domain,
            role,
            count,
            share: 0,
            perEngine: { PERPLEXITY: count },
        });
        const rows = topCitedDomains(
            [
                share("mine.com", "client", 0),
                share("rival.com", "comp", 2),
                share("big.com", "other", 9),
                share("silent.com", "other", 0),
                share("mid.com", "other", 5),
            ],
            3,
        );
        expect(rows.map((d) => d.domain)).toEqual(["mine.com", "big.com", "mid.com"]);
        const totals = { PERPLEXITY: 10 };
        expect(domainOnEngine(rows[1]!, "PERPLEXITY", totals)).toEqual({
            cited: 9,
            answers: 10,
            share: 0.9,
        });
        // No answer on a platform: no share to take, which is not 0%.
        expect(domainOnEngine(rows[1]!, "GEMINI", totals).share).toBeNull();
        expect(peakShare(rows, ["PERPLEXITY", "GEMINI"], totals)).toBe(0.9);
    });

    it("sends every citation to exactly one of you, rivals or other sites", () => {
        const sov = shareOfVoice(index, index.prompts, index.engines, latestRun);
        const links = roleFlow(sov.domains, index.engines);
        const total = sov.domains.reduce((sum, d) => sum + d.count, 0);
        expect(links.reduce((sum, l) => sum + l.value, 0)).toBe(total);
        expect(links.every((l) => l.value > 0)).toBe(true);
    });
});

const positions = (id: string, at: string, list: Partial<ConsolidatedPosition>[]): PositionsView =>
    ({
        consolidation: { id, consolidated_at: at, window_runs: 3 },
        positions: list.map((p) => ({
            prompt_id: "p1",
            engine: "PERPLEXITY",
            samples: 6,
            failed_samples: 0,
            cited: false,
            best_rank: null,
            citation_rate: 0,
            citation_rate_low: null,
            citation_rate_high: null,
            mention_rate: 0,
            mention_rate_low: null,
            mention_rate_high: null,
            ...p,
        })),
        history: [],
        runs_since_last: 0,
    }) as unknown as PositionsView;

describe("trend figures", () => {
    it("shares its x axis with the rate charts", () => {
        const frame = runFrame(index, null, index.engines);
        const points = runPoints(index, null);
        expect(frame.labels).toEqual(points.map((p) => p.label));
        expect(frame.labels).toEqual(Object.keys(perRunSeries(index, null, index.engines).basis));
        for (const e of index.engines) {
            expect(frame.counts[e]!.length).toBe(frame.labels.length);
            for (const c of frame.counts[e]!)
                if (c) expect(c.cited).toBeLessThanOrEqual(c.answered);
        }
    });

    it("marks a run where a platform answered with another model and ignores a missing name", () => {
        const base = (atlas as unknown as AtlasDataset).snapshots[0]!;
        const runs = ["r1", "r2", "r3", "r4"].map((run_id, i) => ({
            ...(atlas as unknown as AtlasDataset).runs[0]!,
            run_id,
            started_at: `2026-09-0${i + 1}T00:00:00Z`,
            finished_at: `2026-09-0${i + 1}T01:00:00Z`,
        }));
        const models = ["sonar", "unavailable", "sonar", "sonar-pro"];
        const custom = new AtlasIndex({
            ...(atlas as unknown as AtlasDataset),
            runs,
            snapshots: runs.map((r, i) => ({
                ...base,
                run_id: r.run_id,
                engine: "PERPLEXITY" as const,
                model: models[i]!,
                captured_at: r.started_at,
                samples: 2,
                failed_samples: 0,
                client_cited: i > 1,
                client_best_rank: i > 1 ? i : null,
            })),
        });
        const frame = runFrame(custom, null, ["PERPLEXITY"]);
        expect(frame.changes).toEqual([
            { index: 3, engine: "PERPLEXITY", from: "sonar", to: "sonar-pro" },
        ]);
        expect(frame.counts.PERPLEXITY!.map((c) => breadthShare(c))).toEqual([0, 0, 1, 1]);
        // No position where the brand was not cited: a gap, not a rank of zero.
        expect(frame.rank.PERPLEXITY).toEqual([null, null, 2, 3]);
    });

    it("counts prompts cited per window and takes the middle best position", () => {
        const views = [
            positions("c2", "2026-09-20T00:00:00Z", [
                { prompt_id: "a", cited: true, best_rank: 1 },
                { prompt_id: "b", cited: true, best_rank: 4 },
                { prompt_id: "c", cited: false },
                { prompt_id: "d", failed_samples: 6 },
            ]),
            positions("c1", "2026-09-10T00:00:00Z", [
                { prompt_id: "a", engine: "GEMINI", cited: true },
            ]),
        ];
        const frame = windowFrame(views, null, ["PERPLEXITY"]);
        expect(frame.labels.length).toBe(2);
        // Oldest first; the earlier window has no Perplexity answer at all.
        expect(frame.counts.PERPLEXITY).toEqual([null, { cited: 2, answered: 3 }]);
        expect(frame.rank.PERPLEXITY).toEqual([null, 2.5]);
        expect(frame.changes).toEqual([]);
        expect(breadthShare(null)).toBeNull();
    });

    it("reads one prompt's rate with the range stored beside it", () => {
        const views = [
            positions("c1", "2026-09-10T00:00:00Z", [
                {
                    prompt_id: "a",
                    citation_rate: 0.5,
                    citation_rate_low: 0.2,
                    citation_rate_high: 0.8,
                    mention_rate: 1,
                },
                { prompt_id: "b", citation_rate: 1 },
            ]),
        ];
        const band = promptBand(views, "a", ["PERPLEXITY", "GEMINI"], "citation");
        expect(band.series.PERPLEXITY).toEqual([{ rate: 0.5, low: 0.2, high: 0.8, answers: 6 }]);
        expect(band.series.GEMINI).toEqual([null]);
        // An older window stored no range: the rate stands alone, nothing is invented.
        expect(promptBand(views, "a", ["PERPLEXITY"], "mention").series.PERPLEXITY![0]).toEqual({
            rate: 1,
            low: null,
            high: null,
            answers: 6,
        });
    });
});

const cell = (kind: CellKind): CellView => ({ kind }) as CellView;
const promptResult = (id: string, subtopic: string): PromptResult =>
    ({ prompt: { id, prompt_id: id, subtopic }, due_on: [] }) as unknown as PromptResult;

describe("battleground figures", () => {
    const engines = ["PERPLEXITY", "GEMINI"];
    const kinds: Record<string, CellKind> = {
        "a|PERPLEXITY": "linked",
        "a|GEMINI": "absent",
        "b|PERPLEXITY": "competitor",
        "b|GEMINI": "unsampled",
        "c|PERPLEXITY": "mentioned",
        "c|GEMINI": "linked",
    };
    const groups = buildMatrix(
        [promptResult("a", "Pricing"), promptResult("b", "Pricing"), promptResult("c", "Reviews")],
        engines as never,
        (r, e) => cell(kinds[`${r.prompt.prompt_id}|${e}`]!),
    );

    it("counts the matrix cells per platform and leaves unsampled ones out of the shares", () => {
        const [px, gm] = platformStates(groups, engines);
        expect(px).toMatchObject({
            counts: { linked: 1, mentioned: 1, competitor: 1, absent: 0 },
            sampled: 3,
            unsampled: 0,
        });
        expect(gm).toMatchObject({ sampled: 2, unsampled: 1 });
        const pricing = groups.find((g) => g.subtopic === "Pricing")!;
        expect(topicCell(pricing, "PERPLEXITY")).toEqual({ linked: 1, sampled: 2, prompts: 2 });
        expect(topicCell(pricing, "GEMINI")).toEqual({ linked: 0, sampled: 1, prompts: 2 });
    });

    it("compares only the cells sampled in both windows", () => {
        const after = cellKinds(groups, engines);
        expect(after.get("b|GEMINI")).toBe("unsampled");
        const before = new Map<string, CellKind>([
            ["a|PERPLEXITY", "absent"],
            ["a|GEMINI", "absent"],
            ["b|PERPLEXITY", "competitor"],
            ["b|GEMINI", "linked"], // sampled before, not now: nothing to compare
            ["c|PERPLEXITY", "unsampled"], // sampled now, not before
        ]);
        const m = cellMovement(before, after);
        expect(m).toMatchObject({ compared: 3, changed: 1, skipped: 3 });
        expect(m.links).toEqual([
            { from: "competitor", to: "competitor", value: 1 },
            { from: "absent", to: "linked", value: 1 },
            { from: "absent", to: "absent", value: 1 },
        ]);
        expect(m.links.reduce((sum, l) => sum + l.value, 0)).toBe(m.compared);
    });
});
