/** The Overview tab as a file: every change and quote, not only the ones that fit. */
import type { ActionCard, InsightChange, Insights, Project } from "@/api/endpoints";
import { ENGINE_LABEL } from "@/app/theme";
import { actionTitle, humanize } from "@/lib/actionTypes";
import { pagesForEngine } from "@/lib/pages";
import { link, prose, rate, table, type ExportBlock } from "./doc";

const platform = (engine: string) => ENGINE_LABEL[engine] ?? engine;

const VERDICT: Record<string, string> = {
    winning: "Winning",
    losing: "Losing",
    present: "Present",
    invisible: "Invisible",
};

export const CHANGE_LABEL: Record<string, string> = {
    flip_up: "Now cited",
    flip_down: "No longer cited",
    rank_up: "Rank up",
    rank_down: "Rank down",
    new_competitor: "New competitor",
    lost_platform: "Lost platform",
};

export function confidenceNote(insights: Insights | undefined, project: Project): string | null {
    const basis = insights?.basis;
    if (!basis?.low_confidence) return null;
    if (basis.computed_from === "stored_run") {
        return `Low confidence: these figures rest on one stored run (${basis.samples} answers) that was not a full crawl of this project. Treat them as early signals.`;
    }
    return `Low confidence: these figures rest on ${basis.crawls} of the ${project.consolidation_runs} crawls the project asks for (${basis.samples} answers). Treat them as early signals.`;
}

export function healthBlocks(insights: Insights, project: Project): ExportBlock[] {
    const rivals = project.client.competitor_domains;
    const pages = new Map(
        insights.health.map((h) => [h.engine, pagesForEngine(insights, h.engine, rivals)]),
    );
    return [
        table(
            "Where you stand, by platform",
            insights.health,
            [
                { title: "Platform", value: (h) => platform(h.engine) },
                {
                    title: "Verdict",
                    value: (h) =>
                        h.samples
                            ? `${VERDICT[h.verdict] ?? h.verdict}${h.losing_to ? ` to ${h.losing_to}` : ""}`
                            : "Not measured",
                },
                {
                    title: "Cited",
                    kind: "rate",
                    note: "Share of answers that link one of your pages",
                    value: (h) =>
                        h.samples
                            ? rate(
                                  h.cited_rate,
                                  { total: h.samples },
                                  { low: h.cited_rate_low, high: h.cited_rate_high },
                              )
                            : null,
                },
                {
                    title: "Named",
                    kind: "rate",
                    note: "Share of answers that name the brand in the text",
                    value: (h) =>
                        h.samples
                            ? rate(
                                  h.mention_rate,
                                  { total: h.samples },
                                  { low: h.mention_rate_low, high: h.mention_rate_high },
                              )
                            : null,
                },
                {
                    title: "Best position",
                    kind: "number",
                    note: "1 is the first link in an answer",
                    value: (h) => h.best_rank,
                    blank: "never cited",
                },
                {
                    title: "Change in cited rate",
                    kind: "percent",
                    note: "In percentage points, against the window before",
                    value: (h) => h.delta_cited_rate,
                    blank: "no earlier window",
                },
                { title: "Prompts", kind: "number", value: (h) => h.prompts },
                { title: "Crawls", kind: "number", value: (h) => h.crawls, dataOnly: true },
                {
                    title: "Volatility",
                    kind: "percent",
                    value: (h) => h.volatility,
                    dataOnly: true,
                },
                {
                    title: "Your most cited page",
                    kind: "link",
                    dataOnly: true,
                    value: (h) => link(pages.get(h.engine)?.client?.url),
                },
                {
                    title: "Top rival page",
                    kind: "link",
                    dataOnly: true,
                    value: (h) => link(pages.get(h.engine)?.rival?.url),
                },
            ],
            { empty: "No platform data yet." },
        ),
    ];
}

/** The server sends at most fifty changes; at that length the list is cut. */
const CHANGES_SENT = 50;

export function changeBlocks(changes: InsightChange[], empty: string): ExportBlock[] {
    return [
        table(
            "What changed",
            changes,
            [
                { title: "Change", value: (c) => CHANGE_LABEL[c.kind] ?? c.kind },
                { title: "Prompt", value: (c) => c.prompt_text },
                { title: "Platform", value: (c) => platform(c.engine) },
                { title: "Before", value: (c) => c.before },
                { title: "After", value: (c) => c.after },
                {
                    title: "Detail",
                    value: (c) => (c.text === c.prompt_text ? null : c.text),
                    dataOnly: true,
                },
            ],
            {
                empty,
                note:
                    changes.length >= CHANGES_SENT
                        ? `The first ${changes.length} changes; there may be more.`
                        : undefined,
            },
        ),
    ];
}

export function topActionBlocks(actions: ActionCard[], open: number): ExportBlock[] {
    if (!actions.length) return prose("Top actions", ["No open action."]);
    return [
        table(
            "Top actions",
            actions,
            [
                { title: "What to do", value: (a) => actionTitle(a) },
                { title: "How", value: (a) => humanize(a.prescription, a.subtopic) },
                {
                    title: "Platform",
                    value: (a) => (a.engine ? platform(a.engine) : "Every platform"),
                },
                { title: "Topic", value: (a) => a.subtopic.trim() },
            ],
            { basis: `The ${actions.length} highest-impact of ${open} open actions.` },
        ),
    ];
}
