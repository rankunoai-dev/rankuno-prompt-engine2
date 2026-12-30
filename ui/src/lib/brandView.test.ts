import type { BrandRow, BrandTopic, QuestionRow } from "@/api/endpoints";
import fixture from "@/mocks/fixtures/brand_performance.json";
import {
    countGroups,
    counted,
    intentsOf,
    linkKind,
    orderText,
    ownerWord,
    scoredBrands,
    words,
} from "./brandView";

const brands = fixture.brands as unknown as BrandRow[];
const questions = fixture.questions as unknown as QuestionRow[];

describe("brand view helpers", () => {
    it("groups every question into exactly one standing", () => {
        const counts = countGroups(fixture.question_outcomes);
        expect(counts).toEqual({ behind: 3, level: 0, ahead: 2, open: 1 });
        expect(Object.values(counts).reduce((a, b) => a + b, 0)).toBe(questions.length);
    });

    it("counts standings from the server, so a cut table does not understate them", () => {
        // 61 questions, of which the page may hold only the first rows.
        const counts = countGroups({ missing: 30, weak: 9, shared: 4, strong: 10, open: 8 });
        expect(counts).toEqual({ behind: 39, level: 4, ahead: 10, open: 8 });
        expect(countGroups({ unheard: 3 })).toEqual({ behind: 0, level: 0, ahead: 0, open: 0 });
    });

    it("draws only brands with scored sentences and names the rest", () => {
        const view = scoredBrands(brands);
        expect(view.shown.map((b) => b.brand)).toEqual(["GEP", "Coupa"]);
        expect(view.notScored).toEqual(["SAP Ariba", "Ivalua"]);
        expect(view.hidden).toBe(0);
    });

    it("keeps the client and cuts the least scored rivals", () => {
        const view = scoredBrands(brands, 0);
        expect(view.shown.map((b) => b.brand)).toEqual(["GEP"]);
        expect(view.hidden).toBe(1);
    });

    it("does not call a brand nobody names not scored", () => {
        const silent = { ...brands[2]!, named: { ...brands[2]!.named, hits: 0 } };
        expect(scoredBrands([silent]).notScored).toEqual([]);
    });

    it("lists intents by how many questions hold them", () => {
        const intents = intentsOf(fixture.topics as unknown as BrandTopic[]);
        expect(intents.map((i) => [i.label, i.prompts])).toEqual([
            ["Commercial", 4],
            ["Informational", 1],
            ["Transactional", 1],
        ]);
    });

    it("says a missing place as a dash, never as zero", () => {
        expect(orderText(null)).toBe("—");
        expect(orderText(1.666)).toBe("1.7");
    });

    it("counts one of something in the singular", () => {
        expect(counted(1, "answer")).toBe("1 answer");
        expect(counted(1296, "answer")).toBe("1,296 answers");
        expect(counted(0, "site")).toBe("0 sites");
    });

    it("puts plain words on codes", () => {
        expect(words("NOT_KNOWN")).toBe("Not known");
        expect(linkKind("google.com/maps")).toBe("Google Maps");
        expect(linkKind("example.com/x")).toBe("example.com/x");
        expect(ownerWord({ owner: "competitor", owner_brand: "Coupa" })).toBe("Coupa");
        expect(ownerWord({ owner: "other", owner_brand: "" })).toBe("Third party");
    });
});
