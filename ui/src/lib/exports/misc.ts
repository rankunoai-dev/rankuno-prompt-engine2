/** The pages with one table each: Trends, the project list, the alert history. */
import type { AlertRecord, Engine, Project, ReportRecord } from "@/api/endpoints";
import { ENGINE_COLOR, ENGINE_LABEL, ENGINE_SHORT } from "@/app/theme";
import type { TrendSeries } from "@/lib/trends";
import { chart, table, type ExportBlock, type Field } from "./doc";

/** One rate chart of the Trends page, with what each point rests on beside it. */
export function trendBlocks(
    title: string,
    series: TrendSeries,
    metric: "citation" | "mention",
    engines: Engine[],
    words: { point: string; counted: string; basis: string },
): ExportBlock[] {
    const labels = Object.keys(series.basis);
    const at = new Map(series[metric].map((p) => [`${p.date}|${p.engine}`, p.value]));
    return [
        chart(
            table(
                title,
                labels,
                [
                    { title: words.point, value: (label) => label },
                    ...engines.map((e): Field<string> => ({
                        title: ENGINE_SHORT[e] ?? e,
                        kind: "percent",
                        blank: "not asked",
                        value: (label) => at.get(`${label}|${e}`),
                    })),
                    {
                        title: words.counted,
                        kind: "number",
                        note: "How much each point rests on",
                        value: (label) => series.basis[label],
                    },
                ],
                { basis: words.basis },
            ),
            {
                shape: "line",
                series: engines.map((e, i) => ({ column: i + 1, colour: ENGINE_COLOR[e] })),
                limit: 60,
            },
        ),
    ];
}

export const projectBlocks = (projects: Project[]): ExportBlock[] => [
    table(
        "Projects",
        projects,
        [
            { title: "Project", value: (p) => p.name },
            { title: "Brand", value: (p) => p.client.brand_name },
            { title: "Line of business", value: (p) => p.client.lob },
            {
                title: "Platforms",
                kind: "list",
                value: (p) => p.engines.map((e) => ENGINE_LABEL[e] ?? e),
            },
            { title: "Crawled", value: (p) => p.interval },
            { title: "Active", kind: "flag", value: (p) => p.enabled },
            {
                title: "Crawls per consolidation",
                kind: "number",
                value: (p) => p.consolidation_runs,
                dataOnly: true,
            },
            {
                title: "Your sites",
                kind: "list",
                value: (p) => p.client.domains,
                dataOnly: true,
            },
            {
                title: "Rival sites",
                kind: "list",
                value: (p) => p.client.competitor_domains,
                dataOnly: true,
            },
            { title: "Created", kind: "date", value: (p) => p.created_at, dataOnly: true },
        ],
        { empty: "No project matches the search." },
    ),
];

export const reportBlocks = (reports: ReportRecord[]): ExportBlock[] => [
    table("Reports made", reports, [
        { title: "Report", value: (r) => r.title },
        { title: "Covers", value: (r) => r.window_label || null },
        { title: "Kind", value: (r) => (r.kind === "workbook" ? "Workbook" : "Executive report") },
        { title: "Made", kind: "datetime", value: (r) => r.created_at },
        { title: "State", value: (r) => r.state },
        { title: "Why it failed", dataOnly: true, value: (r) => r.error },
        { title: "Summary by", value: (r) => r.narrative_source },
        { title: "Pages", kind: "number", value: (r) => r.pages },
        { title: "Rows", kind: "number", value: (r) => r.rows },
        { title: "Rows with a note", kind: "number", dataOnly: true, value: (r) => r.flagged_rows },
        { title: "Captures", kind: "number", dataOnly: true, value: (r) => r.runs_in_scope },
        { title: "Answers", kind: "number", dataOnly: true, value: (r) => r.answers_in_scope },
        { title: "Emailed to", kind: "number", note: "Recipients", value: (r) => r.emailed_to },
    ]),
];

export const alertBlocks = (
    alerts: AlertRecord[],
    reason: (code: string | null) => string,
): ExportBlock[] => [
    table("Alert history", alerts, [
        { title: "When", kind: "datetime", value: (a) => a.fired_at },
        { title: "What", value: (a) => a.title },
        { title: "Detail", value: (a) => a.detail },
        { title: "Platform", value: (a) => (a.engine ? ENGINE_LABEL[a.engine] : null) },
        { title: "Sent", value: (a) => (a.delivered ? a.channels.join(", ") || "Yes" : "No") },
        {
            title: "Why not",
            value: (a) => (a.delivered ? null : (a.error ?? reason(a.suppressed_reason))),
        },
    ]),
];
