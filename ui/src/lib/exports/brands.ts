/**
 * The Brand performance tab as a file (ADR 0039). Every rate keeps its count
 * and range, a brand nobody scored says so, and a cut list says how long it is.
 */
import type {
    BrandPerformance,
    BrandRow,
    BrandTally,
    BrandTrend,
    SourceRow,
    TrendBrand,
    TrendCell,
    TrendChange,
    TrendPoint,
    VisibilityRate,
} from "@/api/endpoints";
import { ENGINE_LABEL } from "@/app/theme";
import { changeText, pointLabel } from "@/lib/brandTrend";
import { OUTCOME, linkKind, ownerWord, words } from "@/lib/brandView";
import { link, rate, table, type Cell, type ExportBlock, type Field } from "./doc";

const platform = (e: string) => ENGINE_LABEL[e] ?? e;
const pooled = (r: VisibilityRate): Cell => (r.total ? rate(r.rate, r, r) : null);
const NOT_SCORED = "not scored";
const whose = (b: { owner: string }) => (b.owner === "client" ? "The brand" : "Rival");
/** "Coupa (4)": a brand and the answers of the row naming it. */
const named = (tallies: BrandTally[]) => tallies.map((t) => `${t.brand} (${t.answers})`);

const sentiment = <R>(of: (row: R) => BrandRow["sentiment"]): Field<R>[] => [
    {
        title: "Favourable",
        kind: "rate",
        blank: NOT_SCORED,
        note: "Positive sentences over all scored sentences about the brand",
        value: (r) => pooled(of(r).favourable),
    },
    { title: "Positive", kind: "number", dataOnly: true, value: (r) => of(r).positive },
    { title: "Neutral", kind: "number", dataOnly: true, value: (r) => of(r).neutral },
    { title: "Negative", kind: "number", dataOnly: true, value: (r) => of(r).negative },
];

export const brandBlocks = (view: BrandPerformance): ExportBlock[] => [
    table(
        "Tracked brands",
        view.brands,
        [
            { title: "Brand", value: (b) => b.brand },
            { title: "Whose", value: whose },
            { title: "Named in", kind: "rate", value: (b) => pooled(b.named) },
            {
                title: "Share of mentions",
                kind: "percent",
                decimals: 1,
                note: "Its answers over the same count for every tracked brand; adds to 100%",
                value: (b) => b.share,
            },
            {
                title: "Average place",
                kind: "number",
                decimals: 1,
                note: "Among the tracked brands of the answers naming it; 1 is first",
                value: (b) => b.order.mean,
            },
            { title: "Named first", kind: "number", value: (b) => b.order.first },
            { title: "Links to its site", kind: "rate", value: (b) => pooled(b.cited) },
            ...sentiment<BrandRow>((b) => b.sentiment),
        ],
        {
            basis: `${view.scope.answers} answers to ${view.scope.prompts} questions.`,
            note: view.unreviewed.brands
                ? `${view.unreviewed.brands} more names were found by a reader and are not reviewed. They are in no share.`
                : null,
            empty: "No stored answer matches this period and these filters.",
        },
    ),
];

export const platformBlocks = (view: BrandPerformance): ExportBlock[] => [
    table(
        "Brands by platform",
        view.brands.flatMap((b) => b.engines.map((e) => ({ b, e }))),
        [
            { title: "Brand", value: ({ b }) => b.brand },
            { title: "Platform", value: ({ e }) => platform(e.engine) },
            { title: "Named in", kind: "rate", value: ({ e }) => pooled(e.named) },
            {
                title: "Share of the platform's mentions",
                kind: "percent",
                decimals: 1,
                value: ({ e }) => e.share,
            },
            {
                title: "Average place",
                kind: "number",
                decimals: 1,
                value: ({ e }) => e.order.mean,
            },
            ...sentiment<{ e: BrandRow["engines"][number] }>(({ e }) => e.sentiment),
        ],
    ),
];

export const questionBlocks = (view: BrandPerformance): ExportBlock[] => [
    table(
        "Questions",
        view.questions,
        [
            { title: "Question", value: (q) => q.prompt },
            { title: "Topic", value: (q) => q.topic },
            { title: "Standing", value: (q) => OUTCOME[q.outcome].label },
            {
                title: "Settled",
                kind: "flag",
                note: "The gap is wider than the 95% ranges; otherwise another run could change it",
                value: (q) => (q.outcome === "open" ? null : q.settled),
            },
            { title: "You are named in", kind: "rate", value: (q) => pooled(q.client) },
            { title: "Rival named most", value: (q) => q.top_rival || null },
            { title: "Brands named", kind: "list", value: (q) => named(q.brands) },
            { title: "Intent", dataOnly: true, value: (q) => words(q.intent) },
            {
                title: "The question names",
                dataOnly: true,
                value: (q) =>
                    q.names === "client" ? "You" : q.names === "rival" ? "A rival" : "No brand",
            },
            ...view.scope.engines.map((engine): Field<BrandPerformance["questions"][number]> => ({
                title: platform(engine),
                dataOnly: true,
                blank: "not asked",
                value: (q) => {
                    const cell = q.engines.find((e) => e.engine === engine);
                    return cell ? OUTCOME[cell.outcome].label : null;
                },
            })),
        ],
        {
            total: view.total_questions,
            empty: "No question in this scope.",
            note: "Brands named gives the answers naming each, of the question's answers.",
        },
    ),
];

export const topicBlocks = (view: BrandPerformance): ExportBlock[] => [
    table("Topics and intent", view.topics, [
        { title: "Topic", value: (t) => t.topic },
        { title: "Questions", kind: "number", value: (t) => t.prompts },
        { title: "Share of questions", kind: "percent", value: (t) => t.share },
        { title: "You are named in", kind: "rate", value: (t) => pooled(t.client) },
        {
            title: "Intents",
            kind: "list",
            value: (t) => Object.entries(t.intents).map(([i, n]) => `${words(i)}: ${n}`),
        },
    ]),
];

function sourceFields(pages: boolean): Field<SourceRow>[] {
    return [
        {
            title: pages ? "Page" : "Site",
            kind: "link",
            value: (s) => link(`https://${s.key}`, s.key),
        },
        ...(pages
            ? ([
                  { title: "Title", dataOnly: true, value: (s) => s.title || null },
              ] satisfies Field<SourceRow>[])
            : []),
        { title: "Whose", value: ownerWord },
        {
            title: "Citations",
            kind: "number",
            note: "A page counts once per answer that links it",
            value: (s) => s.citations,
        },
        { title: "Share of citations", kind: "percent", decimals: 1, value: (s) => s.share },
        { title: "Answers", kind: "number", value: (s) => s.answers },
        { title: "Questions", kind: "number", value: (s) => s.prompts },
        ...(pages
            ? []
            : ([
                  { title: "Pages", kind: "number", value: (s) => s.pages },
              ] satisfies Field<SourceRow>[])),
        { title: "Brands named there", kind: "list", value: (s) => named(s.brands) },
        { title: "Platforms", kind: "list", dataOnly: true, value: (s) => s.engines.map(platform) },
    ];
}

export const sourceBlocks = (view: BrandPerformance): ExportBlock[] => [
    table("Cited sites", view.domains, sourceFields(false), {
        total: view.total_domains,
        basis: `${view.scope.citations} citations.`,
        empty: "No answer in this scope links a source.",
    }),
    table("Cited pages", view.pages, sourceFields(true), {
        total: view.total_pages,
        empty: "No answer in this scope links a source.",
    }),
    ...(view.platform_links.length
        ? [
              table(
                  "Search engines' own links",
                  view.platform_links,
                  [
                      { title: "Kind of link", value: (s: SourceRow) => linkKind(s.key) },
                      { title: "Links", kind: "number", value: (s: SourceRow) => s.citations },
                      { title: "Answers", kind: "number", value: (s: SourceRow) => s.answers },
                  ] satisfies Field<SourceRow>[],
                  { note: "Not sources: in no share and no total above." },
              ),
          ]
        : []),
];

interface PeriodLine {
    point: TrendPoint;
    change: TrendChange | undefined;
}
interface BrandLine {
    point: TrendPoint;
    brand: TrendBrand;
    cell: TrendCell;
}

/**
 * The trend as a file (ADR 0040): what each period held, then every tracked
 * brand in every period that has an answer. A period nobody ran in is in the
 * first table with no run, and in no row of the second: it has no figure.
 */
export function trendBlocks(trend: BrandTrend): ExportBlock[] {
    const { grain, matched } = trend.scope;
    const unit = grain === "week" ? "Week starting" : "Month";
    const when = (r: { point: TrendPoint }) => pointLabel(r.point, grain, true);
    const periods: PeriodLine[] = trend.points.map((point, index) => ({
        point,
        change: trend.changes.find((c) => c.index === index),
    }));
    const lines: BrandLine[] = trend.points.flatMap((point, index) =>
        trend.brands.flatMap((brand) => {
            const cell = brand.points[index];
            return cell ? [{ point, brand, cell }] : [];
        }),
    );
    const scope = matched ? " Same questions only." : "";
    return [
        table<PeriodLine>(
            "Periods read",
            periods,
            [
                { title: unit, value: when },
                { title: "Period", dataOnly: true, value: (r) => r.point.key },
                { title: "First day", dataOnly: true, value: (r) => r.point.start },
                { title: "Last day", dataOnly: true, value: (r) => r.point.end },
                { title: "Runs", kind: "number", value: (r) => r.point.runs },
                { title: "Answers", kind: "number", value: (r) => r.point.answers },
                { title: "Questions", kind: "number", value: (r) => r.point.prompts },
                { title: "Platforms", kind: "list", value: (r) => r.point.engines.map(platform) },
                {
                    title: "Changed from the period before",
                    blank: "same questions and platforms",
                    value: (r) => (r.change ? changeText(r.change) : null),
                },
            ],
            {
                basis: `One row per ${grain}.${scope}`,
                note: `A ${grain} with no run is a gap: it has no figure below, which is not a zero.`,
                empty: "No period holds an answer in this scope.",
            },
        ),
        table<BrandLine>(
            "Brands over time",
            lines,
            [
                { title: unit, value: when },
                { title: "Brand", value: (r) => r.brand.brand },
                { title: "Whose", value: (r) => whose(r.brand) },
                { title: "Named in", kind: "rate", value: (r) => pooled(r.cell.named) },
                {
                    title: "Share of mentions",
                    kind: "percent",
                    decimals: 1,
                    note: "Its answers over the same count for every tracked brand; adds to 100% in a period",
                    value: (r) => r.cell.share,
                },
                {
                    title: "Average place",
                    kind: "number",
                    decimals: 1,
                    note: "Among the tracked brands of the answers naming it; 1 is first",
                    value: (r) => r.cell.order.mean,
                },
                { title: "Named first", kind: "number", value: (r) => r.cell.order.first },
                { title: "Links to its site", kind: "rate", value: (r) => pooled(r.cell.cited) },
                {
                    title: "Favourable",
                    kind: "rate",
                    blank: NOT_SCORED,
                    note: "Positive sentences over all scored sentences about the brand",
                    value: (r) => pooled(r.cell.favourable),
                },
            ],
            {
                basis: `Every tracked brand in every ${grain} that holds an answer.${scope}`,
                empty: "No period holds an answer in this scope.",
            },
        ),
    ];
}
