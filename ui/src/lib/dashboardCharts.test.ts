import type {
    ConsolidatedPosition,
    Insights,
    PositionsView,
    PromptResult,
    VisibilityBrand,
    VisibilityOverview,
    VisibilityTopic,
} from "@/api/endpoints";
import {
    changeCounts,
    platformMembership,
    sourceClassesUsed,
    sourceMix,
    windowSeries,
} from "./overviewCharts";
import {
    LINKED,
    NAMED,
    namedAndLinked,
    pairStates,
    plottableBrands,
    topSources,
    topicsOnce,
} from "./visibilityCharts";

const ENGINES = ["GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH"];

const position = (over: Partial<ConsolidatedPosition>): ConsolidatedPosition =>
    ({
        prompt_id: "p1",
        engine: "CHATGPT_SEARCH",
        samples: 4,
        failed_samples: 0,
        cited_samples: 0,
        cited: false,
        mentioned: false,
        ...over,
    }) as ConsolidatedPosition;

const result = (id: string, snapshots: Record<string, object>): PromptResult =>
    ({ prompt: { prompt_id: id }, snapshots }) as unknown as PromptResult;

describe("overview figures", () => {
    it("reads consolidated verdicts when a window has answers", () => {
        const m = platformMembership(
            [
                position({ prompt_id: "p1", engine: "CHATGPT_SEARCH", cited: true }),
                position({ prompt_id: "p1", engine: "GOOGLE_AI_OVERVIEW", mentioned: true }),
                position({ prompt_id: "p2", engine: "CHATGPT_SEARCH" }),
                // never answered: no verdict, so the prompt is not counted from it
                position({ prompt_id: "p3", engine: "CHATGPT_SEARCH", failed_samples: 4 }),
                // a platform outside the project is ignored
                position({ prompt_id: "p4", engine: "GEMINI", cited: true }),
            ],
            [result("ignored", {})],
            ENGINES,
            "cited",
        );
        expect(m.source).toBe("consolidation");
        expect(m.prompts).toBe(2);
        expect(m.memberships).toEqual([["CHATGPT_SEARCH"], []]);
    });

    it("falls back to the latest crawl and applies the same majority rule", () => {
        const results = [
            result("p1", {
                CHATGPT_SEARCH: {
                    samples: 4,
                    failed_samples: 0,
                    client_cited: true,
                    mention_rate: 0.5,
                },
                GOOGLE_AI_OVERVIEW: {
                    samples: 2,
                    failed_samples: 0,
                    client_cited: false,
                    mention_rate: 0.49,
                },
            }),
            result("p2", {
                CHATGPT_SEARCH: { samples: 2, failed_samples: 2, client_cited: false },
            }),
        ];
        const cited = platformMembership([], results, ENGINES, "cited");
        expect(cited.source).toBe("latest_crawl");
        // p2 has no answer anywhere, so it is not a prompt "on no platform"
        expect(cited.memberships).toEqual([["CHATGPT_SEARCH"]]);
        const named = platformMembership(undefined, results, ENGINES, "named");
        expect(named.memberships).toEqual([["CHATGPT_SEARCH"]]);
        expect(platformMembership(undefined, undefined, ENGINES, "cited").source).toBe("none");
    });

    it("pools the answers of a window instead of averaging prompt rates", () => {
        const view = (id: string, at: string, positions: ConsolidatedPosition[]): PositionsView =>
            ({ consolidation: { id, consolidated_at: at }, positions }) as unknown as PositionsView;
        const series = windowSeries(
            [
                view("c2", "2026-02-01T00:00:00Z", [
                    position({ engine: "CHATGPT_SEARCH", samples: 10, cited_samples: 9 }),
                    position({ engine: "CHATGPT_SEARCH", samples: 2, cited_samples: 0 }),
                ]),
                view("c1", "2026-01-01T00:00:00Z", [
                    position({ engine: "CHATGPT_SEARCH", samples: 4, failed_samples: 4 }),
                ]),
            ],
            ENGINES,
            (iso) => iso.slice(0, 7),
        );
        expect(series.labels).toEqual(["2026-01", "2026-02"]);
        expect(series.ids).toEqual(["c1", "c2"]);
        // 9 of 12 answers, not the mean of 90% and 0%
        expect(series.cited.CHATGPT_SEARCH).toEqual([null, 0.75]);
        // a platform with no answer in a window is a gap, never 0%
        expect(series.cited.GOOGLE_AI_OVERVIEW).toEqual([null, null]);
        expect(series.answers).toEqual([0, 12]);
    });

    it("splits citations by the kind of site and drops a platform with none", () => {
        const trust = [
            { engine: "CHATGPT_SEARCH", domain_class: "client", citations: 3 },
            { engine: "CHATGPT_SEARCH", domain_class: "publisher", citations: 5 },
            { engine: "CHATGPT_SEARCH", domain_class: "odd_new_class", citations: 1 },
            { engine: "GEMINI", domain_class: "client", citations: 9 },
        ] as Insights["trust_profile"];
        const rows = sourceMix(trust, ENGINES);
        expect(rows).toHaveLength(1);
        expect(rows[0]).toMatchObject({ engine: "CHATGPT_SEARCH", total: 9 });
        expect(sourceClassesUsed(rows)).toEqual(["client", "publisher", "odd_new_class"]);
    });

    it("counts moves by kind and reads a new competitor as neither gain nor loss", () => {
        const changes = [
            { kind: "flip_up" },
            { kind: "flip_up" },
            { kind: "rank_down" },
            { kind: "new_competitor" },
        ] as Insights["changes"];
        expect(changeCounts(changes).map((c) => [c.kind, c.tone, c.count])).toEqual([
            ["flip_up", "gain", 2],
            ["rank_down", "loss", 1],
            ["new_competitor", "watch", 1],
        ]);
    });
});

describe("visibility figures", () => {
    const rate = (hits: number, total: number) => ({
        hits,
        total,
        rate: total ? hits / total : null,
    });
    const headline = (named: number, linked: number, linkedOnly: number, total: number) =>
        ({
            visibility: rate(named, total),
            citations: rate(linked, total),
            cited_without_mention: linkedOnly,
        }) as VisibilityOverview["headline"];

    it("splits answers into named only, both, linked only and neither", () => {
        const overlap = namedAndLinked(headline(137, 75, 10, 300));
        const count = (key: string) => overlap.combos.find((c) => c.key === key)?.count ?? 0;
        expect(count(NAMED)).toBe(72);
        expect(count(`${NAMED}+${LINKED}`)).toBe(65);
        expect(count(LINKED)).toBe(10);
        expect(overlap.none).toBe(153);
        expect(overlap.perSet).toEqual({ [NAMED]: 137, [LINKED]: 75 });
        expect(72 + 65 + 10 + overlap.none).toBe(overlap.total);
    });

    it("leaves out a region nobody is in", () => {
        const overlap = namedAndLinked(headline(913, 627, 0, 1334));
        expect(overlap.combos.map((c) => c.key)).toEqual([`${NAMED}+${LINKED}`, NAMED]);
        expect(overlap.none).toBe(421);
    });

    it("keeps the three pair states adding up to the pairs in scope", () => {
        const states = pairStates({
            performing_prompts: 88,
            prompt_opportunities: 18,
            open_field_pairs: 44,
        } as NonNullable<VisibilityOverview["counters"]>);
        expect(states.map((s) => s.key)).toEqual(["present", "rival", "open"]);
        expect(states.reduce((sum, s) => sum + s.value, 0)).toBe(150);
    });

    it("lists a topic once though it sits in both topic tables", () => {
        const topic = (name: string, prompts: number) =>
            ({ topic: name, prompts }) as VisibilityTopic;
        const topics = topicsOnce({
            performing_topics: [topic("b", 3), topic("a", 3)],
            topic_opportunities: [topic("a", 3), topic("c", 9)],
        } as VisibilityOverview);
        expect(topics.map((t) => t.topic)).toEqual(["c", "a", "b"]);
    });

    it("ranks sources by answers and brands by how often they are named", () => {
        const sources = [
            { domain: "a.com", answers: 2 },
            { domain: "b.com", answers: 7 },
            { domain: "c.com", answers: 5 },
        ] as VisibilityOverview["source_opportunities"];
        expect(topSources(sources, 2).map((s) => s.domain)).toEqual(["b.com", "c.com"]);
        expect(topSources(undefined)).toEqual([]);

        const brand = (name: string, hits: number, order: number) =>
            ({ name, answers: rate(hits, 100), mean_order: order, prompts: 1 }) as VisibilityBrand;
        const brands = plottableBrands(
            [brand("rare", 1, 4), brand("common", 30, 2), brand("unplaced", 9, 0)],
            2,
        );
        // a brand with no position cannot be placed on the chart
        expect(brands.map((b) => b.name)).toEqual(["common", "rare"]);
    });
});
