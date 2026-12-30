/**
 * Reading priorities and advice (ADR 0042). A priority is a gap the page's own
 * tables show, counted by code. An advice card is a model's wording of one gap,
 * written from facts the server lists with it; nothing here scores or ranks.
 */
import type {
    AdviceCard,
    AdviceSection,
    AdviceStatus,
    BrandAdvice,
    Priority,
} from "@/api/endpoints";
import { counted } from "@/lib/brandView";

/** The four parts of the page, in the order they are read. */
export const SECTIONS: AdviceSection[] = ["performance", "drivers", "perception", "questions"];

export const SECTION_LABEL: Record<AdviceSection, string> = {
    performance: "Brand performance",
    drivers: "What drives it",
    perception: "How the brand is described",
    questions: "What people ask",
};

export const ADVICE_STATUS_LABEL: Record<AdviceStatus, string> = {
    approved: "Approved",
    pending: "Not reviewed",
    dismissed: "Dismissed",
};

/** "44 answers": the gap as a count a reader can find in the tables. */
export const sizeText = (priority: Priority): string =>
    counted(priority.size, priority.unit === "answers" ? "answer" : "sentence");

/**
 * Whether a card still describes today's figures: `closed` when its gap is no
 * longer listed, `moved` when the answers or one of its facts changed since.
 */
export type Freshness = "current" | "moved" | "closed";

export function freshness(card: AdviceCard): Freshness {
    if (card.closed) return "closed";
    return card.current && card.moved.length === 0 ? "current" : "moved";
}

export const FRESHNESS_LABEL: Record<Freshness, string> = {
    current: "Written from these answers",
    moved: "Written before the latest answers",
    closed: "Its gap is no longer listed",
};

export interface Gap {
    priority: Priority;
    /** The advice written about it for this period, if any. */
    card: AdviceCard | null;
}

export interface AdviceGroup {
    section: AdviceSection;
    label: string;
    /** The section's gaps, the largest first. */
    gaps: Gap[];
    /** Cards about a gap that is no longer in the list. */
    earlier: AdviceCard[];
}

/** The gaps and cards of each section; a section with neither is left out. */
export function bySection(view: BrandAdvice): AdviceGroup[] {
    const cards = new Map(view.cards.map((card) => [card.priority_key, card]));
    const listed = new Set(view.priorities.map((p) => p.key));
    return SECTIONS.map((section) => ({
        section,
        label: SECTION_LABEL[section],
        gaps: view.priorities
            .filter((p) => p.section === section)
            .sort((a, b) => a.rank - b.rank || a.key.localeCompare(b.key))
            .map((priority) => ({ priority, card: cards.get(priority.key) ?? null })),
        earlier: view.cards.filter((c) => c.section === section && !listed.has(c.priority_key)),
    })).filter((group) => group.gaps.length > 0 || group.earlier.length > 0);
}

/** "7 priorities · 5 advice cards, 3 not reviewed". */
export function adviceSummary(view: BrandAdvice): string {
    const gaps = view.priorities.length;
    const parts = [`${gaps} ${gaps === 1 ? "priority" : "priorities"}`];
    if (view.cards.length) {
        const pending = view.cards.filter((c) => c.status === "pending").length;
        parts.push(
            counted(view.cards.length, "advice card") +
                (pending ? `, ${pending} not reviewed` : ""),
        );
    }
    return parts.join(" · ");
}

/** "was … now …" as one line, for a file. */
export const movedText = (change: AdviceCard["moved"][number]): string =>
    `${change.was} Now: ${change.now || "no longer counted."}`;
