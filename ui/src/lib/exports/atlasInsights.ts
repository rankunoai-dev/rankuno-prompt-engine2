/** The Atlas views on gaps, page coverage and stored insights, as files. */
import type { AtlasPrompt, Insights } from "@/api/endpoints";
import { contentGaps, type AtlasIndex } from "@/lib/atlas";
import { platform, short, words, type AtlasScope } from "./atlas";
import { figures, link, rate, table, type ExportBlock, type Field } from "./doc";

export function gapBlocks({ index, prompts, engines, asOf }: AtlasScope): ExportBlock[] {
    const gaps = contentGaps(index, prompts, engines, asOf);
    return [
        ...figures("Content gaps", [
            {
                label: "Prompts with no page",
                value: gaps.reduce((n, g) => n + g.prompts.length, 0),
            },
            { label: "Pages to create", value: gaps.length },
            {
                label: "Searches a month behind them",
                value: gaps.reduce((n, g) => n + g.volume, 0),
                note: "Added up per prompt; prompts can share a keyword",
            },
            { label: "Already cited", value: gaps.reduce((n, g) => n + g.alreadyCited, 0) },
        ]),
        table(
            "The prompts each new page would answer",
            gaps.flatMap((g) => g.prompts.map((p) => ({ g, p }))),
            [
                { title: "Page needed", value: (r) => r.g.subtopic },
                { title: "Prompt", value: (r) => r.p.prompt_text },
                { title: "Stage", value: (r) => words(r.p.decision_stage) },
                { title: "Searches a month", kind: "number", value: (r) => r.p.search_volume },
                {
                    title: "Cited on",
                    kind: "list",
                    blank: "no platform",
                    value: (r) =>
                        engines
                            .filter((e) => index.latest(r.p.prompt_id, e, asOf)?.client_cited)
                            .map(platform),
                },
            ],
            {
                note: "Page brief: answer the page's prompts in the first 100 words, with one definition sentence and a question-and-answer block per prompt.",
                empty: "No content gap in the current selection.",
            },
        ),
    ];
}

export function coverageBlocks({ index, prompts, engines, asOf }: AtlasScope): ExportBlock[] {
    const pages = new Map<string, AtlasPrompt[]>();
    for (const p of prompts.filter((x) => !x.content_gap && x.mapped_url))
        pages.set(p.mapped_url!, [...(pages.get(p.mapped_url!) ?? []), p]);
    const rows = [...pages.entries()].sort((a, b) => b[1].length - a[1].length);
    return [
        table(
            "Landing-page coverage",
            rows,
            [
                { title: "Landing page", kind: "link", value: ([url]) => link(url) },
                { title: "Prompts", kind: "number", value: ([, ps]) => ps.length },
                ...engines.map((e): Field<(typeof rows)[number]> => ({
                    title: `${short(e)}: cited`,
                    kind: "rate",
                    value: ([, ps]) => {
                        const hits = ps.filter(
                            (p) => index.latest(p.prompt_id, e, asOf)?.client_cited,
                        ).length;
                        return rate(hits / ps.length, { hits, total: ps.length });
                    },
                })),
                {
                    title: "The prompts",
                    kind: "list",
                    dataOnly: true,
                    value: ([, ps]) => ps.map((p) => p.prompt_text),
                },
            ],
            { empty: "No prompt in view has a page mapped to it." },
        ),
    ];
}

export const fanoutBlocks = (data: Insights): ExportBlock[] => [
    table(
        "What the platforms searched for",
        data.fanout,
        [
            { title: "Search", value: (f) => f.query },
            { title: "Platforms", kind: "list", value: (f) => f.engines.map(platform) },
            { title: "Prompts", kind: "number", value: (f) => f.prompts },
            { title: "Topic", value: (f) => f.subtopic },
            { title: "Your site covers it", kind: "flag", value: (f) => f.client_covered },
        ],
        { empty: "No search has been stored yet." },
    ),
];

export const trustBlocks = (data: Insights): ExportBlock[] => [
    table("What kind of site each platform cites", data.trust_profile, [
        { title: "Platform", value: (t) => platform(t.engine) },
        { title: "Kind of site", value: (t) => words(t.domain_class) },
        { title: "Share of its citations", kind: "percent", value: (t) => t.share },
        { title: "Citations", kind: "number", value: (t) => t.citations },
    ]),
];

export const claimBlocks = (data: Insights, index: AtlasIndex): ExportBlock[] => [
    table(
        "Claims and who they are credited to",
        data.claims,
        [
            { title: "Claim", value: (c) => c.sentence },
            { title: "Credited to", value: (c) => c.domain },
            {
                title: "Whose",
                value: (c) => (c.is_client ? "Yours" : c.is_competitor ? "Rival" : "Other"),
            },
            { title: "Platform", value: (c) => platform(c.engine) },
            { title: "Page", kind: "link", value: (c) => link(c.url), dataOnly: true },
            {
                title: "Prompt",
                dataOnly: true,
                value: (c) => index.promptById.get(c.prompt_id)?.prompt_text,
            },
        ],
        { empty: "No claim has been recorded." },
    ),
];

export const winningPageBlocks = (data: Insights): ExportBlock[] => [
    table("Pages that win the citations", data.winning_pages, [
        { title: "Page", kind: "link", value: (p) => link(p.url, p.title) },
        { title: "Site", value: (p) => p.domain },
        { title: "Citations", kind: "number", value: (p) => p.citations },
        { title: "Prompts", kind: "number", value: (p) => p.prompts },
        { title: "Platforms", kind: "list", value: (p) => p.engines.map(platform) },
    ]),
];
