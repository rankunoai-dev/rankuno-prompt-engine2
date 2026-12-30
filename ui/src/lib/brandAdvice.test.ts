import type { AdviceCard, BrandAdvice, Priority } from "@/api/endpoints";
import fixture from "@/mocks/fixtures/brand_advice.json";
import {
    ADVICE_STATUS_LABEL,
    FRESHNESS_LABEL,
    SECTIONS,
    SECTION_LABEL,
    adviceSummary,
    bySection,
    freshness,
    movedText,
    sizeText,
} from "./brandAdvice";

const view = fixture as unknown as BrandAdvice;
const card = (id: string) => view.cards.find((c) => c.advice_id === id)!;
const gap = (more: Partial<Priority>): Priority => ({
    key: "k",
    section: "performance",
    rank: 1,
    title: "A gap",
    size: 1,
    unit: "answers",
    facts: [],
    unreviewed: false,
    ...more,
});
const written = (more: Partial<AdviceCard>): AdviceCard => ({ ...card("3f9c1a2b7d4e"), ...more });

describe("priorities and advice, read from the view", () => {
    it("names the four sections in the order the page reads them", () => {
        expect(SECTIONS.map((s) => SECTION_LABEL[s])).toEqual([
            "Brand performance",
            "What drives it",
            "How the brand is described",
            "What people ask",
        ]);
        expect(ADVICE_STATUS_LABEL.pending).toBe("Not reviewed");
    });

    it("says a gap's size in the unit it was counted in", () => {
        expect(sizeText(gap({ size: 44 }))).toBe("44 answers");
        expect(sizeText(gap({ size: 1 }))).toBe("1 answer");
        expect(sizeText(gap({ size: 1200, unit: "sentences" }))).toBe("1,200 sentences");
        expect(sizeText(gap({ size: 1, unit: "sentences" }))).toBe("1 sentence");
    });

    it("tells a card written from today's answers from one that is not", () => {
        expect(freshness(card("3f9c1a2b7d4e"))).toBe("current");
        // Other answers, or a fact that reads differently: either makes it old.
        expect(freshness(card("c4e07f19a2d3"))).toBe("moved");
        expect(freshness(written({ current: false }))).toBe("moved");
        expect(
            freshness(written({ moved: [{ fact_id: "named:GEP", was: "Then.", now: "Now." }] })),
        ).toBe("moved");
        // A gap that is gone outranks every other reason.
        expect(freshness(card("d91b3e60f7c2"))).toBe("closed");
        expect(freshness(written({ closed: true }))).toBe("closed");
        expect(FRESHNESS_LABEL.moved).toBe("Written before the latest answers");
    });

    it("puts each gap in its section, the largest first, with the card written about it", () => {
        const groups = bySection(view);
        expect(groups.map((g) => g.label)).toEqual(SECTIONS.map((s) => SECTION_LABEL[s]));
        const keys = (section: string) =>
            groups.find((g) => g.section === section)!.gaps.map((g) => g.priority.key);
        expect(keys("performance")).toEqual(["platform-low", "not-linked"]);
        expect(keys("perception")).toEqual([
            "negative-sentences",
            "theme-negative:ease-of-use",
            "theme-rival-only:pricing",
        ]);
        const performance = groups[0]!;
        expect(performance.gaps.map((g) => g.card?.advice_id ?? null)).toEqual([
            "3f9c1a2b7d4e",
            null,
        ]);
        // A card whose gap is no longer listed is kept, under its own section.
        expect(performance.earlier.map((c) => c.advice_id)).toEqual(["d91b3e60f7c2"]);
        expect(groups.slice(1).every((g) => g.earlier.length === 0)).toBe(true);
    });

    it("orders by rank whatever order the server sent, and drops an empty section", () => {
        const shuffled: BrandAdvice = {
            ...view,
            priorities: [
                gap({ key: "b", rank: 2, section: "questions" }),
                gap({ key: "a", rank: 1, section: "questions" }),
            ],
            cards: [written({ priority_key: "gone", section: "drivers" })],
        };
        const groups = bySection(shuffled);
        expect(groups.map((g) => g.section)).toEqual(["drivers", "questions"]);
        expect(groups[0]!.gaps).toEqual([]);
        expect(groups[0]!.earlier).toHaveLength(1);
        expect(groups[1]!.gaps.map((g) => g.priority.key)).toEqual(["a", "b"]);
        expect(bySection({ ...view, priorities: [], cards: [] })).toEqual([]);
    });

    it("sums up what is listed and what nobody reviewed", () => {
        expect(adviceSummary(view)).toBe("7 priorities · 5 advice cards, 3 not reviewed");
        expect(adviceSummary({ ...view, cards: [] })).toBe("7 priorities");
        expect(
            adviceSummary({
                ...view,
                priorities: [gap({})],
                cards: [written({ status: "approved" })],
            }),
        ).toBe("1 priority · 1 advice card");
    });

    it("writes a changed fact as one line, and says when it is no longer counted", () => {
        expect(movedText({ fact_id: "f", was: "It was 3.", now: "It is 4." })).toBe(
            "It was 3. Now: It is 4.",
        );
        expect(movedText({ fact_id: "f", was: "It was 3.", now: "" })).toBe(
            "It was 3. Now: no longer counted.",
        );
    });
});
