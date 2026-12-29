/** The Runs tab as a file. Always internal: it is our operations and spend. */
import type {
    Consolidation,
    PositionsView,
    Project,
    ProjectRunRecord,
    RunJob,
    RunRow,
} from "@/api/endpoints";
import { fmtDuration } from "@/app/format";
import { ENGINE_LABEL } from "@/app/theme";
import { describeRequest } from "@/lib/jobs";
import { prose, table, type ExportBlock } from "./doc";

export function consolidationBlocks(
    view: PositionsView | undefined,
    project: Project,
): ExportBlock[] {
    const since = view?.runs_since_last ?? 0;
    return [
        ...prose("Consolidated positioning", [
            `${since} crawl(s) since the last consolidation; one happens after every ${project.consolidation_runs} full crawls.`,
        ]),
        table<Consolidation>(
            "Consolidation history",
            view?.history ?? [],
            [
                { title: "Consolidated", kind: "datetime", value: (c) => c.consolidated_at },
                { title: "Crawls", kind: "number", value: (c) => c.window_runs },
                { title: "Positions", kind: "number", value: (c) => c.positions_count },
                { title: "Started by", value: (c) => c.trigger },
                { title: "First answer", kind: "datetime", value: (c) => c.first_run_at },
                { title: "Last answer", kind: "datetime", value: (c) => c.last_run_at },
                { title: "Note", value: (c) => c.note, dataOnly: true },
                { title: "Id", value: (c) => c.id, dataOnly: true },
            ],
            { empty: "No consolidation yet." },
        ),
    ];
}

function outcome(j: RunJob): string | null {
    if (j.error) return `Failed: ${j.error}`;
    if (!j.outcome) return j.progress.message || null;
    if (!j.outcome.batches) return j.outcome.reason || "Nothing was due";
    const warnings = j.outcome.warnings.length;
    return `${j.outcome.statuses.join(", ")}${warnings ? `, ${warnings} warning(s)` : ""}`;
}

export function jobBlocks(jobs: RunJob[] | undefined): ExportBlock[] {
    return [
        table(
            "Queued and recent runs",
            jobs ?? [],
            [
                { title: "State", value: (j) => j.state },
                { title: "Requested", kind: "datetime", value: (j) => j.created_at },
                {
                    title: "Asked for",
                    value: (j) =>
                        Object.keys(ENGINE_LABEL)
                            .sort((a, b) => b.length - a.length)
                            .reduce((t, e) => t.split(e).join(ENGINE_LABEL[e]), describeRequest(j)),
                },
                { title: "Checks done", kind: "number", value: (j) => j.progress.checks_done },
                {
                    title: "Checks planned",
                    kind: "number",
                    value: (j) => j.progress.checks_total || null,
                    blank: "not known",
                },
                { title: "Calls", kind: "number", value: (j) => j.progress.engine_calls },
                {
                    title: "Took (min:s)",
                    value: (j) =>
                        j.started_at && j.finished_at
                            ? fmtDuration(Date.parse(j.finished_at) - Date.parse(j.started_at))
                            : null,
                },
                { title: "Outcome", value: outcome },
            ],
            {
                basis: "Runs since the server last started.",
                empty: "No run has been queued since the server started.",
            },
        ),
    ];
}

export function crawlBlocks(crawls: ProjectRunRecord[] | undefined): ExportBlock[] {
    return [
        table(
            "Crawl history",
            crawls ?? [],
            [
                { title: "Started", kind: "datetime", value: (c) => c.started_at },
                { title: "Finished", kind: "datetime", value: (c) => c.finished_at },
                { title: "Prompts run", kind: "number", value: (c) => c.prompts_run },
                { title: "Batches", kind: "number", value: (c) => c.batches },
                {
                    title: "Coverage",
                    note: "Only a full crawl counts towards a consolidation",
                    value: (c) => (c.full ? "Full" : "Partial"),
                },
                { title: "Statuses", kind: "list", value: (c) => c.statuses ?? [] },
                {
                    title: "Pipeline runs",
                    kind: "list",
                    value: (c) => c.run_ids ?? [],
                    dataOnly: true,
                },
            ],
            { empty: "No crawl recorded yet." },
        ),
    ];
}

export function pipelineBlocks(runs: RunRow[] | undefined, lob: string): ExportBlock[] {
    return [
        table(
            "Pipeline runs",
            runs ?? [],
            [
                { title: "Started", kind: "datetime", value: (r) => r.started_at },
                { title: "Prompts", kind: "number", value: (r) => r.prompts_selected },
                { title: "Calls", kind: "number", value: (r) => r.engine_calls },
                { title: "Failed", kind: "number", value: (r) => r.failed_engine_calls },
                {
                    title: "Estimated spend",
                    kind: "usd",
                    decimals: 2,
                    note: "What was set aside before the run, not what the vendors charged",
                    value: (r) => r.estimated_cost_usd,
                },
                {
                    title: "Finished",
                    kind: "datetime",
                    value: (r) => r.finished_at,
                    dataOnly: true,
                },
                { title: "Run", value: (r) => r.run_id, dataOnly: true },
            ],
            {
                basis: `Every run stored for the line of business "${lob}", which more than one project can share.`,
                empty: "No completed pipeline run for this line of business yet.",
            },
        ),
    ];
}
