/**
 * The Atlas views as files. Platform names are words here: on screen some
 * tables show a coloured dot, which means nothing on a printed page.
 */
import type { AtlasPrompt, AtlasSnapshot, Engine } from "@/api/endpoints";
import { ENGINE_COLOR, ENGINE_LABEL, ENGINE_SHORT } from "@/app/theme";
import {
    engineScoreboard,
    mean,
    rateBands,
    regDomain,
    shareOfVoice,
    stageHeatmap,
    STAGES,
    type AtlasFilters,
    type AtlasIndex,
    type DomainShare,
} from "@/lib/atlas";
import { chart, figures, link, rate, table, type ExportBlock, type Field } from "./doc";

export interface AtlasScope {
    index: AtlasIndex;
    prompts: AtlasPrompt[];
    engines: Engine[];
    asOf: string | null;
}

export const platform = (e: string) => ENGINE_LABEL[e] ?? e;
export const short = (e: string) => ENGINE_SHORT[e] ?? e;
export const words = (v: string | null | undefined) => {
    const text = (v ?? "").toLowerCase().replace(/_/g, " ");
    return text ? text[0]!.toUpperCase() + text.slice(1) : null;
};
const ROLE = { client: "Yours", comp: "Rival", other: "Other" } as const;
const colours = (engines: string[], from: number) =>
    engines.map((e, i) => ({ column: from + i, colour: ENGINE_COLOR[e] }));

/** The answer rate of a snapshot, or nothing when every one of its calls failed. */
const cited = (s: AtlasSnapshot | null) => {
    const usable = s ? s.samples - s.failed_samples : 0;
    return s && usable > 0
        ? rate(s.client_citation_rate, { hits: s.client_cited_samples, total: usable })
        : null;
};

export function atlasScope(filters: AtlasFilters, engines: Engine[], shown: number, all: number) {
    return [
        { label: "Prompts", value: `${shown} of ${all}` },
        { label: "Platforms", value: engines.map(platform).join(", ") },
        { label: "Prompt type", value: words(filters.promptType) },
        { label: "Decision stage", value: words(filters.stage) },
        { label: "Search intent", value: words(filters.intent) },
        {
            label: "Citation status",
            value: filters.cited
                ? { yes: "Client cited", no: "Not cited", gap: "Content gap" }[filters.cited]
                : null,
        },
        { label: "Verdict", value: words(filters.verdict) },
        { label: "Cites the site", value: filters.domain.trim() || null },
        { label: "Search", value: filters.q.trim() || null },
    ];
}

const domainColumns = (engines: Engine[], perEngine: Record<string, number>) => [
    { title: "Site", value: (d: DomainShare) => d.domain },
    { title: "Whose", value: (d: DomainShare) => ROLE[d.role] },
    { title: "Share of answers", kind: "percent" as const, value: (d: DomainShare) => d.share },
    { title: "Answers citing it", kind: "number" as const, value: (d: DomainShare) => d.count },
    ...engines.map((e): Field<DomainShare> => ({
        title: short(e),
        kind: "rate",
        value: (d) => {
            const total = perEngine[e] ?? 0;
            const hits = d.perEngine[e] ?? 0;
            return total ? rate(hits / total, { hits, total }) : null;
        },
    })),
];

/** Every cited site; the screen stops at the first forty. */
export function voiceBlocks({ index, prompts, engines, asOf }: AtlasScope, title: string) {
    const sov = shareOfVoice(index, prompts, engines, asOf);
    return [
        chart(
            table(title, sov.domains, domainColumns(engines, sov.perEngineTotal), {
                basis: `${sov.total} answers in view; one answer is one prompt on one platform. An answer can cite several sites, so the shares do not add to 100%.`,
                empty: "No answer in view cites a site.",
            }),
            {
                shape: "bars",
                series: [{ column: 2 }],
                rowColours: sov.domains.map((d) =>
                    d.role === "client" ? "#1f5eff" : d.role === "comp" ? "#5b6474" : "#b8bfca",
                ),
            },
        ),
    ];
}

export function domainHitBlocks(
    { index, prompts, engines, asOf }: AtlasScope,
    domain: string,
): ExportBlock[] {
    const focus = regDomain(domain);
    const hits = prompts.flatMap((p) =>
        engines.flatMap((e) => {
            const s = index.latest(p.prompt_id, e, asOf);
            const at = s ? s.cited_domains.map(regDomain).indexOf(focus) : -1;
            return s && at >= 0 ? [{ p, e, s, at: at + 1 }] : [];
        }),
    );
    return [
        table(
            `Prompts where ${focus} is cited`,
            hits.sort((a, b) => a.at - b.at),
            [
                { title: "Prompt", value: (h) => h.p.prompt_text },
                { title: "Platform", value: (h) => platform(h.e) },
                { title: `Position of ${focus}`, kind: "number", value: (h) => h.at },
                { title: "Your best position", kind: "number", value: (h) => h.s.client_best_rank },
                { title: "You are cited", kind: "rate", value: (h) => cited(h.s) },
            ],
            { empty: "Not cited in any answer in view." },
        ),
    ];
}

export function kpiBlocks(scope: AtlasScope): ExportBlock[] {
    const { index, prompts, engines, asOf } = scope;
    const latest = prompts.flatMap((p) =>
        engines.map((e) => index.latest(p.prompt_id, e, asOf)).filter((s) => !!s),
    );
    const citedAny = prompts.filter((p) =>
        engines.some((e) => index.latest(p.prompt_id, e, asOf)?.client_cited),
    ).length;
    const branded = prompts.filter((p) => p.prompt_type === "BRANDED").length;
    return [
        ...figures("At a glance", [
            {
                label: "Prompts cited on at least one platform",
                kind: "rate",
                value: prompts.length
                    ? rate(citedAny / prompts.length, { hits: citedAny, total: prompts.length })
                    : null,
            },
            {
                label: "Mean citation rate",
                kind: "percent",
                value: mean(latest.map((s) => s.client_citation_rate)),
                note: "Over every prompt and platform in view",
            },
            {
                label: "Mean mention rate",
                kind: "percent",
                value: mean(latest.map((s) => s.mention_rate)),
                note: "The brand is named in the text",
            },
            {
                label: "Searched the web",
                kind: "percent",
                value: mean(latest.map((s) => s.web_trigger_rate)),
            },
            {
                label: "Prompts with no landing page",
                value: prompts.filter((p) => p.content_gap).length,
            },
            { label: "Branded prompts", value: branded },
            { label: "Non-branded prompts", value: prompts.length - branded },
        ]),
    ];
}

export function scoreboardBlocks({ index, prompts, engines, asOf }: AtlasScope): ExportBlock[] {
    return [
        table("Platform scoreboard", engineScoreboard(index, prompts, engines, asOf), [
            { title: "Platform", value: (b) => platform(b.engine) },
            {
                title: "Prompts cited",
                kind: "rate",
                value: (b) =>
                    b.audited
                        ? rate(b.cited / b.audited, { hits: b.cited, total: b.audited })
                        : null,
            },
            { title: "Mean citation rate", kind: "percent", value: (b) => b.meanCited },
            { title: "Mean mention rate", kind: "percent", value: (b) => b.meanMentioned },
            {
                title: "Median best position",
                kind: "number",
                decimals: 1,
                value: (b) => b.medianBestRank,
            },
            { title: "Searched the web", kind: "percent", value: (b) => b.webTrigger },
            { title: "Failed calls", kind: "number", value: (b) => b.failedSamples },
        ]),
    ];
}

/** Two runs can share a day, so each row carries its full time. */
export function runTrendBlocks({ index, prompts, engines, asOf }: AtlasScope): ExportBlock[] {
    const board = engineScoreboard(index, prompts, engines, asOf);
    const rows = index.runs.map((run, i) => ({ run, i }));
    return [
        chart(
            table(
                "Citation rate by run",
                rows,
                [
                    { title: "Run", kind: "datetime", value: (r) => r.run.started_at },
                    ...board.map((b): Field<(typeof rows)[number]> => ({
                        title: short(b.engine),
                        kind: "percent",
                        value: (r) => b.trend[r.i],
                        blank: "not asked",
                    })),
                ],
                { basis: "Mean over the prompts in view that each run asked." },
            ),
            { shape: "line", series: colours(engines, 1), limit: 60 },
        ),
    ];
}

export function stageBlocks({ index, prompts, engines, asOf }: AtlasScope): ExportBlock[] {
    const heat = stageHeatmap(index, prompts, engines, asOf);
    const cell = (stage: string, e: Engine) => heat.find((h) => h.row === stage && h.engine === e);
    return [
        chart(
            table("Citation rate by decision stage", STAGES, [
                { title: "Stage", value: words },
                {
                    title: "Prompts",
                    kind: "number",
                    value: (s) => prompts.filter((p) => p.decision_stage === s).length,
                },
                ...engines.map((e): Field<string> => ({
                    title: short(e),
                    kind: "percent",
                    value: (s) => cell(s, e)?.value,
                })),
            ]),
            { shape: "bars", series: colours(engines, 2) },
        ),
    ];
}

export function sheetBlocks({ index, engines, asOf }: AtlasScope, rows: AtlasPrompt[]) {
    const per = engines.flatMap((e): Field<AtlasPrompt>[] => {
        const s = (p: AtlasPrompt) => index.latest(p.prompt_id, e, asOf);
        return [
            {
                title: `${short(e)}: cited`,
                kind: "rate",
                blank: "no answer",
                value: (p) => cited(s(p)),
            },
            {
                title: `${short(e)}: named`,
                kind: "percent",
                dataOnly: true,
                value: (p) => (cited(s(p)) ? s(p)?.mention_rate : null),
            },
            {
                title: `${short(e)}: best position`,
                kind: "number",
                dataOnly: true,
                value: (p) => s(p)?.client_best_rank,
            },
        ];
    });
    return [
        table("Master prompt sheet", rows, [
            { title: "Prompt", value: (p) => p.prompt_text },
            { title: "Topic", value: (p) => p.subtopic },
            {
                title: "Searches a month",
                kind: "number",
                value: (p) => p.search_volume,
            },
            ...per,
            {
                title: "Landing page",
                kind: "link",
                blank: "none mapped",
                dataOnly: true,
                value: (p) => link(p.mapped_url),
            },
            { title: "Keyword", value: (p) => p.core_keyword, dataOnly: true },
            {
                title: "Type",
                dataOnly: true,
                value: (p) => (p.prompt_type === "BRANDED" ? "Branded" : "Non-branded"),
            },
            { title: "Stage", value: (p) => words(p.decision_stage), dataOnly: true },
            { title: "Intent", value: (p) => words(p.search_intent), dataOnly: true },
            { title: "Prompt id", value: (p) => p.prompt_id, dataOnly: true },
        ]),
    ];
}

const BANDS = ["0–19%", "20–39%", "40–59%", "60–79%", "80–100%"];

export function platformBlocks(scope: AtlasScope, engine: Engine): ExportBlock[] {
    const { index, prompts, asOf } = scope;
    const own = { ...scope, engines: [engine] };
    const ranked = prompts
        .map((p) => ({ p, s: index.latest(p.prompt_id, engine, asOf) }))
        .filter((x): x is { p: AtlasPrompt; s: AtlasSnapshot } => !!x.s)
        .sort((a, b) => b.s.client_citation_rate - a.s.client_citation_rate);
    const bands = rateBands(index, prompts, engine, asOf).map((n, i) => ({ n, band: BANDS[i]! }));
    return [
        ...scoreboardBlocks(own),
        ...runTrendBlocks(own),
        chart(
            table("How citation rates are spread", bands, [
                { title: "Citation rate", value: (b) => b.band },
                { title: "Prompts", kind: "number", value: (b) => b.n },
            ]),
            { shape: "bars", series: [{ column: 1, colour: ENGINE_COLOR[engine] }] },
        ),
        ...voiceBlocks(own, `Sites ${platform(engine)} cites`),
        table("Prompts by citation rate", ranked, [
            { title: "Prompt", value: (r) => r.p.prompt_text },
            { title: "Cited", kind: "rate", blank: "no answer", value: (r) => cited(r.s) },
            {
                title: "Named",
                kind: "percent",
                value: (r) => (cited(r.s) ? r.s.mention_rate : null),
            },
            { title: "Best position", kind: "number", value: (r) => r.s.client_best_rank },
            {
                title: "Rivals ahead of you",
                kind: "list",
                blank: "none",
                value: (r) =>
                    Object.entries(r.s.competitor_citations)
                        .filter(
                            ([, at]) => r.s.client_best_rank === null || at < r.s.client_best_rank,
                        )
                        .sort((a, b) => a[1] - b[1])
                        .map(([site, at]) => `${site} #${at}`),
            },
            { title: "Stage", value: (r) => words(r.p.decision_stage), dataOnly: true },
        ]),
    ];
}
