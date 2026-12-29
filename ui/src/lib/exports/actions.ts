/**
 * The action checklist as a file: every card the filters leave, with its evidence.
 * Who owns a card and our notes on it go in a file of their own, marked internal.
 */
import type { ActionCard, TrackedPrompt } from "@/api/endpoints";
import { ENGINE_LABEL } from "@/app/theme";
import { ACTION_TYPE_LABEL } from "@/lib/actionTypes";
import { table, type ExportBlock } from "./doc";

const OUTCOME: Record<string, string> = {
    pending: "Waiting for the next window",
    improved: "Improved",
    unchanged: "No change",
    regressed: "Regressed",
};

/** Server copy carries enum names (`CHATGPT_SEARCH`); a reader gets words. */
function words(text: string): string {
    let out = text;
    for (const key of Object.keys(ENGINE_LABEL).sort((a, b) => b.length - a.length))
        out = out.split(key).join(ENGINE_LABEL[key] ?? key);
    return out.trim();
}

const state = (a: ActionCard) =>
    a.status === "done" ? `Done: ${(OUTCOME[a.outcome] ?? a.outcome).toLowerCase()}` : "Open";

export function actionBlocks(
    actions: ActionCard[],
    prompts: TrackedPrompt[] | undefined,
    all: number,
): ExportBlock[] {
    const text = new Map((prompts ?? []).map((p) => [p.prompt_id, p.prompt_text]));
    return [
        table(
            "Actions",
            actions,
            [
                { title: "What to do", value: (a) => words(a.title) },
                { title: "How", value: (a) => words(a.prescription) },
                { title: "Type", value: (a) => ACTION_TYPE_LABEL[a.type] ?? a.type },
                {
                    title: "Platform",
                    value: (a) =>
                        a.engine ? (ENGINE_LABEL[a.engine] ?? a.engine) : "Every platform",
                },
                { title: "Topic", value: (a) => a.subtopic.trim() },
                {
                    title: "Impact",
                    kind: "number",
                    decimals: 1,
                    note: "Ranks the actions against each other; not a forecast",
                    value: (a) => a.impact_score,
                },
                { title: "Status", value: state },
                {
                    title: "Prompts",
                    kind: "list",
                    dataOnly: true,
                    value: (a) => (a.prompt_ids ?? []).map((id) => text.get(id) ?? id),
                },
                { title: "How it is measured", dataOnly: true, value: (a) => words(a.metric) },
                {
                    title: "Evidence: quotes",
                    dataOnly: true,
                    value: (a) => (a.evidence.quotes ?? []).map((q) => q.text).join("\n") || null,
                },
                {
                    title: "Evidence: pages",
                    kind: "list",
                    dataOnly: true,
                    value: (a) => a.evidence.urls ?? [],
                },
                {
                    title: "Evidence: searches the engine ran",
                    kind: "list",
                    dataOnly: true,
                    value: (a) => a.evidence.queries ?? [],
                },
            ],
            {
                basis:
                    actions.length === all
                        ? `All ${all} actions.`
                        : `${actions.length} of ${all} actions: the ones that match the filters.`,
                empty: "No action matches these filters.",
            },
        ),
    ];
}

/** Cards that carry an owner or a note: staff-only, so never in the client's file. */
export const withStaffNotes = (actions: ActionCard[]) => actions.filter((a) => a.owner || a.note);

export function staffNoteBlocks(actions: ActionCard[]): ExportBlock[] {
    const noted = withStaffNotes(actions);
    return [
        table(
            "Action owners and notes",
            noted,
            [
                { title: "What to do", value: (a) => words(a.title) },
                { title: "Topic", value: (a) => a.subtopic.trim() },
                { title: "Status", value: state },
                { title: "Owner", value: (a) => a.owner },
                { title: "Note", value: (a) => a.note },
            ],
            { basis: `${noted.length} of ${actions.length} actions have an owner or a note.` },
        ),
    ];
}
