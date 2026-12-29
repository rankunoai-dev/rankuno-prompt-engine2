/**
 * The kinds of page cited (ADR 0037), as the Visibility dashboard arranges
 * them. Each test pins a rule the grid depends on: every owner's column adds
 * up, nothing unfiled is drawn as a kind, and a cut is counted, not hidden.
 */
import fixture from "@/mocks/fixtures/visibility.json";
import type { VisibilityCitationMix, VisibilityOverview } from "@/api/endpoints";
import {
    UNCLASSIFIED,
    citationGrid,
    citationRows,
    kindLabels,
    sentimentView,
    shareText,
} from "./visibilityCharts";

const mix = (fixture as unknown as VisibilityOverview).citation_mix;

const rival = (name: string, citations: number): VisibilityCitationMix => ({
    owner: "competitor",
    name,
    citations,
    pages: 1,
    answers: 1,
    types: [
        {
            page_type: "homepage",
            label: "Homepage",
            citations,
            pages: 1,
            share: 1,
            examples: [`${name.toLowerCase()}.example`],
        },
    ],
});

describe("citationGrid", () => {
    it("puts every owner in a column and every kind in a row", () => {
        const grid = citationGrid(mix)!;
        expect(grid.owners.map((o) => o.label)).toEqual([
            "All citations",
            "GEP",
            "Coupa",
            "Third parties",
        ]);
        expect(grid.kinds.map((k) => k.label)).toEqual([
            "Product / service page",
            "Listicle / comparison",
            "Blog / article",
            "Review site / directory",
            "Academic / government",
            "Not classified",
        ]);
        expect(grid.kinds[grid.kinds.length - 1]!.key).toBe(UNCLASSIFIED);
        expect(grid.hiddenRivals).toBe(0);
    });

    it("gives each owner shares of its own citations that add up", () => {
        const grid = citationGrid(mix)!;
        for (const owner of grid.owners) {
            const cells = grid.kinds.map((k) => grid.cell(owner.key, k.key));
            const citations = cells.reduce((sum, c) => sum + (c?.citations ?? 0), 0);
            const share = cells.reduce((sum, c) => sum + (c?.share ?? 0), 0);
            expect(citations).toBe(owner.citations);
            expect(share).toBeCloseTo(1, 3);
        }
        const [, gep] = grid.owners;
        expect(grid.cell(gep!.key, "product_service")!.share).toBeCloseTo(8 / 12, 4);
        // GEP has no listicle cited: an absent cell, not a made-up zero row.
        expect(grid.cell(gep!.key, "listicle")).toBeUndefined();
    });

    it("scales colour to the highest share drawn, rounded up to a tenth", () => {
        // GEP's product pages are 66.67% of its citations, the highest cell.
        expect(citationGrid(mix)!.top).toBeCloseTo(0.7, 9);
        expect(citationGrid([mix[0]!])!.top).toBeCloseTo(0.3, 9); // 30% exactly stays 30%
        expect(citationGrid([mix[0]!, rival("Solo", 3)])!.top).toBe(1);
    });

    it("draws the most cited rivals and counts the ones it leaves out", () => {
        const many = [
            mix[0]!,
            mix[1]!,
            ...["A", "B", "C", "D", "E", "F", "G"].map((n, i) => rival(n, 20 - i)),
            mix[3]!,
        ];
        const grid = citationGrid(many)!;
        expect(grid.owners.map((o) => o.label)).toEqual([
            "All citations",
            "GEP",
            "A",
            "B",
            "C",
            "D",
            "E",
            "Third parties",
        ]);
        expect(grid.hiddenRivals).toBe(2);
        expect(citationGrid(many, 0)!.owners.map((o) => o.owner)).toEqual([
            "all",
            "client",
            "third_party",
        ]);
        // Nothing is cut from the table.
        expect(new Set(citationRows(many).map((r) => r.name)).size).toBe(10);
    });

    it("keeps two owners apart when a rival shares a name with a row label", () => {
        const grid = citationGrid([mix[0]!, rival("Third parties", 2), mix[3]!])!;
        expect(new Set(grid.owners.map((o) => o.key)).size).toBe(3);
        expect(grid.cell(grid.owners[1]!.key, "homepage")!.citations).toBe(2);
        expect(grid.cell(grid.owners[2]!.key, "homepage")).toBeUndefined();
    });

    it("has nothing to draw without a citation", () => {
        expect(citationGrid(undefined)).toBeNull();
        expect(citationGrid([])).toBeNull();
        expect(citationGrid([{ ...mix[0]!, citations: 0, types: [] }])).toBeNull();
    });
});

describe("citationRows and labels", () => {
    it("lists one row per owner and kind with unique keys", () => {
        const rows = citationRows(mix);
        expect(rows).toHaveLength(6 + 2 + 2 + 4);
        expect(new Set(rows.map((r) => r.key)).size).toBe(rows.length);
        expect(rows[0]).toMatchObject({
            name: "All citations",
            label: "Product / service page",
            citations: 12,
            pages: 3,
        });
        expect(citationRows(undefined)).toEqual([]);
    });

    it("names a kind as the server does", () => {
        const labels = kindLabels(mix);
        expect(labels.product_service).toBe("Product / service page");
        expect(labels[UNCLASSIFIED]).toBe("Not classified");
        expect(kindLabels(undefined)).toEqual({});
    });

    it("never prints a real share as nothing", () => {
        expect(shareText(0)).toBe("0%");
        expect(shareText(0.002)).toBe("<1%");
        expect(shareText(0.005)).toBe("1%");
        expect(shareText(0.4545)).toBe("45%");
        expect(shareText(1)).toBe("100%");
    });
});

describe("sentimentView", () => {
    const sentiment = (fixture as unknown as VisibilityOverview).sentiment;

    it("draws the brand first and leaves out a brand with nothing scored", () => {
        const view = sentimentView(sentiment);
        expect(view.shown.map((r) => r.brand)).toEqual(["GEP", "Coupa", "JAGGAER"]);
        expect(view.hiddenRivals).toBe(0);
    });

    it("adds up the scored sentences of every brand", () => {
        expect(sentimentView(sentiment).sentences).toBe(40 + 24 + 6);
    });

    it("counts the rivals it cuts, and still counts their sentences", () => {
        const view = sentimentView(sentiment, 1);
        expect(view.shown.map((r) => r.brand)).toEqual(["GEP", "Coupa"]);
        expect(view.hiddenRivals).toBe(1);
        expect(view.sentences).toBe(70);
    });

    it("is empty when nothing has been scored", () => {
        expect(sentimentView(undefined)).toEqual({ shown: [], hiddenRivals: 0, sentences: 0 });
    });
});
