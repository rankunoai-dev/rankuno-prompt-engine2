/**
 * The Visibility tab as a file. Both halves of each toggle go out, every rate
 * keeps its count and range, and a list the server cut says how long it is.
 */
import type {
    VisibilityOverview,
    VisibilityPrompt,
    VisibilityRate,
    VisibilitySource,
    VisibilityTopic,
} from "@/api/endpoints";
import { ENGINE_LABEL } from "@/app/theme";
import { kindLabels, UNCLASSIFIED } from "@/lib/visibilityCharts";
import { figures, link, rate, table, type Cell, type ExportBlock, type Field } from "./doc";

const platform = (e: string) => ENGINE_LABEL[e] ?? e;
const pooled = (r: VisibilityRate): Cell => (r.total ? rate(r.rate, r, r) : null);
const words = (v: string) => v.toLowerCase().replace(/_/g, " ");
/** Why a vendor figure is missing: the two reasons are not the same news. */
const missing = (status: string) =>
    status === "no_data" ? "The vendor has none" : status === "known" ? null : "Not looked up";

const OWNER: Record<string, string> = {
    client: "Yours",
    competitor: "Rival",
    search_engine: "Search engine",
    other: "Other",
};

export function headlineBlocks({ headline: h, scope, enrichment }: VisibilityOverview) {
    return figures("Headline", [
        {
            label: "Visibility",
            kind: "rate",
            value: pooled(h.visibility),
            note: "Answers that name the brand",
        },
        ...(h.non_branded_visibility
            ? [
                  {
                      label: "Visibility without branded prompts",
                      kind: "rate" as const,
                      value: pooled(h.non_branded_visibility),
                  },
              ]
            : []),
        {
            label: "Mean of the platform rates",
            kind: "percent",
            value: h.visibility_mean_of_platforms,
            note: "How some trackers total a score; platforms answer a different number of times",
        },
        {
            label: "Citations",
            kind: "rate",
            value: pooled(h.citations),
            note: "Answers that link one of your pages",
        },
        { label: "Your pages cited", value: h.cited_pages },
        { label: "Cited without being named", value: h.cited_without_mention },
        {
            label: "Prompt and platform pairs naming you",
            value: h.mention_pairs,
            note: `of ${scope.pairs}`,
        },
        {
            label: "AI-adjusted volume (estimate)",
            value: h.ai_volume,
            note: `Monthly searches times a published platform ratio. A search volume is on file for ${enrichment.volume_known} of ${scope.prompts} prompts`,
        },
        { label: "Audience when named (estimate)", value: h.audience },
    ]);
}

export const platformBlocks = (view: VisibilityOverview): ExportBlock[] => [
    table("By platform", view.platforms, [
        { title: "Platform", value: (p) => platform(p.engine) },
        { title: "Named", kind: "rate", value: (p) => pooled(p.visibility) },
        { title: "Cited", kind: "rate", value: (p) => pooled(p.citations) },
        {
            title: "Share of all mentions",
            kind: "percent",
            value: (p) => p.share_of_mentions,
        },
        {
            title: "Your pages cited",
            kind: "number",
            note: "A page two platforms cite counts for both",
            value: (p) => p.cited_pages,
        },
        { title: "Answers", kind: "number", value: (p) => p.answers },
        { title: "Empty answers", kind: "number", dataOnly: true, value: (p) => p.empty_answers },
        {
            title: "AI volume (estimate)",
            kind: "number",
            dataOnly: true,
            value: (p) => p.ai_volume,
        },
        {
            title: "Audience when named (estimate)",
            kind: "number",
            dataOnly: true,
            value: (p) => p.audience,
        },
    ]),
];

const topicVolume: Field<VisibilityTopic>[] = [
    {
        title: "AI volume (estimate)",
        kind: "number",
        note: "Topics can share a keyword, so these do not add up to the headline",
        value: (t) => t.ai_volume,
    },
    {
        title: "Searches a month",
        kind: "number",
        dataOnly: true,
        value: (t) => t.search_volume,
    },
];

export const performingTopicBlocks = (view: VisibilityOverview): ExportBlock[] => [
    table(
        "Your performing topics",
        view.performing_topics,
        [
            { title: "Topic", value: (t) => t.topic },
            { title: "Named", kind: "rate", value: (t) => pooled(t.visibility) },
            { title: "Cited", kind: "rate", value: (t) => pooled(t.citations) },
            { title: "Prompts", kind: "number", value: (t) => t.prompts },
            ...topicVolume,
            {
                title: "Intents",
                kind: "list",
                dataOnly: true,
                value: (t) => Object.entries(t.intents).map(([i, n]) => `${words(i)}: ${n}`),
            },
        ],
        {
            empty: "The brand is named in no topic in this period.",
            total: view.counters.performing_topics,
        },
    ),
];

export const topicGapBlocks = (view: VisibilityOverview): ExportBlock[] => [
    table(
        "Topic opportunities",
        view.topic_opportunities,
        [
            { title: "Topic", value: (t) => t.topic },
            {
                title: "Pairs lost",
                kind: "number",
                note: "A rival is named or linked and you are neither",
                value: (t) => t.opportunity_pairs,
            },
            { title: "Prompts", kind: "number", value: (t) => t.opportunity_prompts },
            { title: "Rivals present", kind: "list", value: (t) => t.rivals },
            ...topicVolume,
        ],
        {
            empty: "No topic has a rival present where the brand is absent.",
            total: view.counters.topic_opportunities,
        },
    ),
];

const count = (hits: number, total: number) => (total ? rate(hits / total, { hits, total }) : null);

function promptTable(title: string, rows: VisibilityPrompt[], total: number, empty: string) {
    return table(
        title,
        rows,
        [
            { title: "Prompt", value: (p) => p.prompt },
            { title: "Topic", value: (p) => p.topic },
            { title: "Platform", value: (p) => platform(p.engine) },
            { title: "Named", kind: "rate", value: (p) => count(p.mentioned_answers, p.answers) },
            { title: "Cited", kind: "rate", value: (p) => count(p.cited_answers, p.answers) },
            { title: "Rivals", kind: "list", value: (p) => p.rivals },
            { title: "Sources", kind: "number", value: (p) => p.sources },
            {
                title: "Searches a month",
                kind: "number",
                note: "For the keyword behind the prompt, which other prompts may share",
                value: (p) => p.search_volume,
            },
            { title: "Keyword", dataOnly: true, value: (p) => p.volume_keyword || null },
            {
                title: "Prompts sharing it",
                kind: "number",
                dataOnly: true,
                value: (p) => p.volume_shared || null,
            },
            { title: "Why no volume", dataOnly: true, value: (p) => missing(p.volume_status) },
            {
                title: "AI volume (estimate)",
                kind: "number",
                dataOnly: true,
                value: (p) => p.ai_volume,
            },
            {
                title: "Brands named",
                kind: "number",
                dataOnly: true,
                blank: "not read",
                value: (p) => p.brands,
            },
            { title: "Intent", dataOnly: true, value: (p) => words(p.intent) || null },
            { title: "Branded", kind: "flag", dataOnly: true, value: (p) => p.branded },
        ],
        { total, empty },
    );
}

export const promptBlocks = (view: VisibilityOverview): ExportBlock[] => [
    promptTable(
        "Prompts where a rival is present and you are not",
        view.prompt_opportunities,
        view.counters.prompt_opportunities,
        "No pair has a rival present where the brand is absent.",
    ),
    promptTable(
        "Prompts where you appear",
        view.performing_prompts,
        view.counters.performing_prompts,
        "The brand is in no answer in this period.",
    ),
];

function sourceTable(
    title: string,
    rows: VisibilitySource[],
    total: number,
    words: { counted: string; empty: string },
) {
    return table(
        title,
        rows,
        [
            { title: "Site", kind: "link", value: (s) => link(`https://${s.domain}`, s.domain) },
            { title: "Whose", value: (s) => OWNER[s.kind] ?? s.kind },
            { title: "Answers", kind: "number", note: words.counted, value: (s) => s.answers },
            { title: "Prompts", kind: "number", value: (s) => s.prompts },
            { title: "Pages", kind: "number", value: (s) => s.urls },
            { title: "Rivals named there", kind: "list", value: (s) => s.rivals },
            {
                title: "Organic visits a month",
                kind: "number",
                note: "To the whole site: its size, not how often it is cited",
                value: (s) => s.organic_traffic,
            },
            {
                title: "Organic keywords",
                kind: "number",
                dataOnly: true,
                value: (s) => s.organic_keywords,
            },
            { title: "Why no visits", dataOnly: true, value: (s) => missing(s.traffic_status) },
        ],
        { total, empty: words.empty },
    );
}

export const sourceBlocks = (view: VisibilityOverview): ExportBlock[] => [
    sourceTable(
        "Sources cited where you are absent",
        view.source_opportunities,
        view.counters.source_opportunities,
        {
            counted: "Answers citing the site that neither name nor link you",
            empty: "Every site cited where the brand is absent is also cited beside it.",
        },
    ),
    sourceTable("Sources cited beside you", view.cited_sources, view.counters.cited_sources, {
        counted: "Answers citing the site that also name you",
        empty: "No answer that names the brand cites a source.",
    }),
];

export const pageBlocks = (view: VisibilityOverview): ExportBlock[] => [
    table(
        "Your cited pages",
        view.cited_pages,
        [
            { title: "Page", kind: "link", value: (p) => link(`https://${p.url}`, p.url) },
            {
                title: "Kind of page",
                blank: "not classified",
                value: (p) =>
                    p.page_type === UNCLASSIFIED
                        ? null
                        : (kindLabels(view.citation_mix)[p.page_type] ?? p.page_type),
            },
            { title: "Prompts", kind: "number", value: (p) => p.prompts },
            { title: "Answers", kind: "number", value: (p) => p.answers },
            { title: "Platforms", kind: "list", value: (p) => p.engines.map(platform) },
        ],
        { total: view.counters.cited_pages, empty: "No page of yours was linked in this period." },
    ),
];

export const brandBlocks = (view: VisibilityOverview): ExportBlock[] => [
    table(
        "Brands nobody configured",
        view.discovered_brands,
        [
            { title: "Brand", value: (b) => b.name },
            {
                title: "Status",
                value: (b) => (b.status === "rival" ? "Accepted rival" : words(b.status)),
            },
            { title: "Kind", value: (b) => words(b.kind) },
            { title: "Named in", kind: "rate", value: (b) => pooled(b.answers) },
            { title: "Prompts", kind: "number", value: (b) => b.prompts },
            {
                title: "Answers without you",
                kind: "number",
                note: "They name this brand and neither name nor link yours",
                value: (b) => b.absent_answers,
            },
            { title: "Platforms", kind: "list", value: (b) => b.engines.map(platform) },
        ],
        {
            basis: `${view.enrichment.answers_read} of ${view.enrichment.answers_readable} answers read for brands.`,
            total: view.counters.discovered_brands,
            empty: view.enrichment.answers_read
                ? "The answers read name no brand beyond those configured."
                : "No answer in this period has been read for brands yet.",
        },
    ),
];
