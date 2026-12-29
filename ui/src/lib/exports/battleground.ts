/** The matrix as a file, and one cell of it as a dossier. */
import type {
    AnswerSample,
    AtlasSnapshot,
    ConsolidatedPosition,
    Engine,
    MentionContext,
    Project,
    PromptResult,
} from "@/api/endpoints";
import { ENGINE_LABEL, ENGINE_SHORT } from "@/app/theme";
import { hostOf } from "@/app/format";
import type { CellView, MatrixGroup } from "@/lib/matrix";
import { roleOf, type PageHit, type PageRole, type PageSplit } from "@/lib/pages";
import { chart, figures, link, prose, rate, table, type ExportBlock, type Field } from "./doc";

const platform = (engine: string) => ENGINE_LABEL[engine] ?? engine;

const STATE: Record<CellView["kind"], string> = {
    linked: "Linked",
    mentioned: "Mentioned only",
    competitor: "Competitor wins",
    absent: "Absent",
    unsampled: "Not sampled",
};

export const ROLE_WORD: Record<PageRole, string> = {
    client: "Yours",
    competitor: "Rival",
    other: "Other",
};

/** The badge's meaning in words: its colour does not survive a printer. */
const badge = (c: CellView) =>
    c.kind === "linked" && c.rank
        ? `Linked #${c.rank}`
        : c.kind === "competitor" && c.competitor
          ? `${STATE.competitor}: ${c.competitor}`
          : STATE[c.kind];

export function matrixBlocks(groups: MatrixGroup[], engines: Engine[], basis: string) {
    const blocks: ExportBlock[] = groups.map((g) =>
        table(
            g.subtopic,
            g.rows,
            [
                {
                    title: "Prompt",
                    value: (r) =>
                        `${r.result.prompt.prompt_text}${r.result.prompt.enabled ? "" : " (paused)"}`,
                },
                ...engines.map((e): Field<MatrixGroup["rows"][number]> => ({
                    title: ENGINE_SHORT[e] ?? e,
                    value: (r) => badge(r.cells[e]!),
                })),
            ],
            {
                basis: `${g.rows.length} prompts, linked on ${g.linked} of ${g.sampled} sampled cells. ${basis}.`,
            },
        ),
    );
    const cells = groups.flatMap((g) =>
        g.rows.flatMap((r) => engines.map((e) => ({ g, r, e, c: r.cells[e]! }))),
    );
    blocks.push(
        table(
            "Every prompt on every platform",
            cells,
            [
                { title: "Topic", value: (x) => x.g.subtopic },
                { title: "Prompt", value: (x) => x.r.result.prompt.prompt_text },
                { title: "Platform", value: (x) => platform(x.e) },
                { title: "State", value: (x) => STATE[x.c.kind] },
                {
                    title: "Cited",
                    kind: "rate",
                    value: (x) =>
                        rate(
                            x.c.citedRate,
                            { total: x.c.samples },
                            { low: x.c.citedLow, high: x.c.citedHigh },
                        ),
                },
                { title: "Named", kind: "percent", value: (x) => x.c.mentionRate },
                { title: "Best position", kind: "number", value: (x) => x.c.rank },
                { title: "Rival cited", value: (x) => x.c.competitor },
                {
                    title: "Your page",
                    kind: "link",
                    dataOnly: true,
                    value: (x) => link(x.c.clientUrl),
                },
                {
                    title: "Rival page",
                    kind: "link",
                    dataOnly: true,
                    value: (x) => link(x.c.competitorUrl),
                },
                {
                    title: "Most cited sites",
                    kind: "list",
                    dataOnly: true,
                    value: (x) => x.c.topDomains,
                },
                { title: "What it said", dataOnly: true, value: (x) => x.c.snippet },
                { title: "Crawls", kind: "number", dataOnly: true, value: (x) => x.c.crawls },
                {
                    title: "Last answered",
                    kind: "datetime",
                    dataOnly: true,
                    value: (x) => x.c.capturedAt,
                },
                { title: "Due for a sample", kind: "flag", dataOnly: true, value: (x) => x.c.due },
            ],
            { basis },
        ),
    );
    return blocks;
}

interface Dossier {
    project: Project;
    result: PromptResult;
    engine: Engine;
    position: ConsolidatedPosition | undefined;
    history: AtlasSnapshot[];
    pages: PageSplit;
    sample: AnswerSample | null;
    samplesInCrawl: number;
    answer: string;
    mentions: MentionContext[];
    links: { url: string; title?: string | null; domain: string; position: number }[];
    consulted: string[];
    queries: string[];
    /** The Atlas has no organic ranks; saying "not ranked" there would be false. */
    organic: boolean;
}

export function dossierBlocks(d: Dossier): ExportBlock[] {
    const { position: p, project } = d;
    const role = (domain: string) => ROLE_WORD[roleOf(domain, project)];
    const usable = d.history.filter((h) => h.samples - h.failed_samples > 0);
    const oldestFirst = [...usable].sort((a, b) => a.captured_at.localeCompare(b.captured_at));
    const page = (title: string, rows: PageHit[], empty: string) =>
        table(
            title,
            rows,
            [
                { title: "Page", kind: "link", value: (h) => link(h.url) },
                { title: "Title", value: (h) => h.title },
                { title: "Crawls citing it", kind: "number", value: (h) => h.hits },
                { title: "Best position", kind: "number", value: (h) => h.bestPosition },
            ],
            { empty },
        );
    const crawls = table(
        "Crawl by crawl",
        oldestFirst,
        [
            { title: "Date", kind: "datetime", value: (h) => h.captured_at },
            {
                title: "Cited",
                kind: "rate",
                value: (h) =>
                    rate(h.client_citation_rate, {
                        hits: h.client_cited_samples,
                        total: h.samples - h.failed_samples,
                    }),
            },
            { title: "Named", kind: "percent", value: (h) => h.mention_rate },
            { title: "Best position", kind: "number", value: (h) => h.client_best_rank },
            { title: "Model", value: (h) => h.model },
        ],
        {
            note:
                usable.length < d.history.length
                    ? `${d.history.length - usable.length} crawls returned no usable answer and are left out.`
                    : undefined,
            empty: `No stored crawl for this prompt on ${platform(d.engine)}.`,
        },
    );
    return [
        ...(p
            ? [
                  ...figures(
                      "Consolidated position",
                      [
                          {
                              label: "Cited",
                              kind: "rate",
                              value: rate(
                                  p.citation_rate,
                                  { hits: p.cited_samples, total: p.samples },
                                  { low: p.citation_rate_low, high: p.citation_rate_high },
                              ),
                          },
                          {
                              label: "Named",
                              kind: "rate",
                              value: rate(
                                  p.mention_rate,
                                  { hits: p.mention_samples, total: p.samples },
                                  { low: p.mention_rate_low, high: p.mention_rate_high },
                              ),
                          },
                          { label: "Best position", value: p.best_rank },
                          { label: "Mean position", value: p.mean_rank, decimals: 1 },
                      ],
                      `${p.samples} answers over ${p.runs} run(s).`,
                  ),
                  table(
                      "Where your link stood",
                      Object.entries(p.rank_distribution ?? {}).sort(
                          (a, b) => (Number(a[0]) || 999) - (Number(b[0]) || 999),
                      ),
                      [
                          { title: "Position", value: ([k]) => (Number(k) ? `#${k}` : k) },
                          { title: "Answers", kind: "number", value: ([, n]) => n },
                      ],
                  ),
                  table(
                      "Sites cited",
                      Object.entries(p.cited_domain_share ?? {}).sort((a, b) => b[1] - a[1]),
                      [
                          { title: "Site", value: ([site]) => site },
                          { title: "Whose", value: ([site]) => role(site) },
                          {
                              title: "Share of answers",
                              kind: "percent",
                              value: ([, share]) => share,
                          },
                          {
                              title: "Best position",
                              kind: "number",
                              note: "Stored for rivals only",
                              value: ([site]) => p.competitor_citations?.[site],
                          },
                      ],
                  ),
              ]
            : []),
        page("Your pages cited", d.pages.client, "No page of yours has been cited here."),
        page("Rival pages cited", d.pages.competitor, "No rival page has been cited here."),
        chart(crawls, { shape: "line", series: [{ column: 1 }, { column: 2 }], limit: 60 }),
        ...prose(
            `The answer${d.samplesInCrawl > 1 ? ` (the first of ${d.samplesInCrawl} in this crawl)` : ""}`,
            d.answer.split(/\n{2,}/),
        ),
        table(
            "Brands in the answers",
            d.mentions,
            [
                {
                    title: "Brand",
                    value: (m) => (m.entity === "client" ? project.client.brand_name : m.entity),
                },
                { title: "Tone", value: (m) => m.polarity?.replace(/_/g, " ") },
                { title: "Sentence", value: (m) => m.sentence },
                { title: "Named with", kind: "number", value: (m) => m.listed_with },
                { title: "Source", value: (m) => m.sourced_via_domain },
            ],
            { empty: "No brand mention is stored for this window." },
        ),
        table(
            "Links in the answer",
            d.links,
            [
                { title: "Position", kind: "number", value: (c) => c.position },
                { title: "Page", kind: "link", value: (c) => link(c.url, c.title) },
                { title: "Site", value: (c) => c.domain },
                { title: "Whose", value: (c) => role(c.domain) },
            ],
            { empty: "The answer links nothing." },
        ),
        table(
            "Read but not cited",
            d.consulted,
            [
                { title: "Page", kind: "link", value: (u) => link(u) },
                { title: "Whose", value: (u) => role(hostOf(u)) },
            ],
            { empty: "The platform reported no page it read and left out." },
        ),
        ...prose("What the platform searched for", d.queries, "bullets"),
        ...(d.organic
            ? figures("Google organic position", [
                  {
                      label: "For the prompt",
                      value: d.result.organic_prompt?.client_position,
                      note: d.result.organic_prompt ? "A dash means not ranked" : "Not checked",
                  },
                  {
                      label: "For the keyword",
                      value: d.result.organic_keyword?.client_position,
                      note: d.result.organic_keyword ? "A dash means not ranked" : "Not checked",
                  },
              ])
            : []),
    ];
}
