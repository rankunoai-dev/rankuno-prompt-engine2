/** The tracked prompts as a file: every row the filters leave. */
import type { Project } from "@/api/endpoints";
import { ENGINE_LABEL, ENGINE_SHORT } from "@/app/theme";
import type { PromptRowView, PromptVerdict } from "@/lib/promptView";
import { rate, table, type ExportBlock, type Field } from "./doc";

const VERDICT: Record<PromptVerdict, string> = {
    linked: "Linked",
    mentioned: "Mentioned only",
    absent: "Absent",
    unsampled: "Not sampled",
};
const words = (v: string | null) => (v ? v.toLowerCase().replace(/_/g, " ") : null);
const platforms = (list: string[]) => list.map((e) => ENGINE_LABEL[e] ?? e);

const pages = (r: PromptRowView) => [
    ...new Set(Object.values(r.result?.snapshots ?? {}).flatMap((s) => s?.client_urls ?? [])),
];

export function promptBlocks(rows: PromptRowView[], all: number, project: Project): ExportBlock[] {
    const perPlatform = project.engines.map((e): Field<PromptRowView> => ({
        title: `${ENGINE_SHORT[e] ?? e}: cited`,
        kind: "rate",
        dataOnly: true,
        blank: "not sampled",
        value: (r) => {
            const s = r.result?.snapshots?.[e];
            const usable = s ? s.samples - s.failed_samples : 0;
            return s && usable > 0
                ? rate(s.client_citation_rate, { hits: s.client_cited_samples, total: usable })
                : null;
        },
    }));
    return [
        table(
            "Tracked prompts",
            rows,
            [
                { title: "Prompt", value: (r) => r.prompt.prompt_text },
                { title: "Topic", value: (r) => r.prompt.subtopic },
                {
                    title: "Verdict",
                    note: "The best result on any platform in the latest crawl",
                    value: (r) => VERDICT[r.verdict],
                },
                {
                    title: "Cited",
                    kind: "percent",
                    note: "Mean of the platforms sampled",
                    value: (r) => r.citedRate,
                },
                {
                    title: "Named",
                    kind: "percent",
                    note: "Mean of the platforms sampled",
                    value: (r) => r.mentionRate,
                },
                { title: "Linked on", kind: "list", value: (r) => platforms(r.linkedOn) },
                {
                    title: "Searches a month",
                    kind: "number",
                    note: "From the research pass; a dash means not in it",
                    value: (r) => r.searchVolume,
                },
                { title: "Intent", value: (r) => words(r.intent), dataOnly: true },
                { title: "Stage", value: (r) => words(r.stage), dataOnly: true },
                { title: "Keyword", value: (r) => r.prompt.keyword, dataOnly: true },
                { title: "Your pages cited", kind: "list", value: pages, dataOnly: true },
                ...perPlatform,
                {
                    title: "Sampled on",
                    kind: "list",
                    value: (r) => platforms(r.sampledOn),
                    dataOnly: true,
                },
                { title: "Due on", kind: "list", value: (r) => platforms(r.dueOn), dataOnly: true },
                {
                    title: "Interval",
                    value: (r) => r.prompt.interval ?? project.interval,
                    dataOnly: true,
                },
                {
                    title: "Platforms asked",
                    kind: "list",
                    value: (r) => platforms(r.prompt.engines ?? project.engines),
                    dataOnly: true,
                },
                {
                    title: "Starred",
                    kind: "flag",
                    value: (r) => r.prompt.important,
                    dataOnly: true,
                },
                { title: "On", kind: "flag", value: (r) => r.prompt.enabled, dataOnly: true },
                {
                    title: "Updated",
                    kind: "datetime",
                    value: (r) => r.prompt.updated_at,
                    dataOnly: true,
                },
            ],
            {
                basis:
                    rows.length === all
                        ? `All ${all} tracked prompts.`
                        : `${rows.length} of ${all} tracked prompts: the ones that match the filters.`,
                empty: "No prompt matches these filters.",
            },
        ),
    ];
}
