import type { VizTable } from "@/components/viz/Frame";
import { fromViz } from "./fromViz";

/** One text column, then a right-aligned column per list of printed cells. */
function printed(cells: Record<string, string[]>): VizTable<number> {
    const names = Object.keys(cells);
    return {
        rowKey: (i) => String(i),
        rows: cells[names[0]!]!.map((_, i) => i),
        columns: [
            { title: "Name", key: "name", render: (i) => `row ${i}` },
            ...names.map((title) => ({
                title,
                key: title,
                align: "right" as const,
                render: (i: number) => cells[title]![i],
            })),
        ],
    };
}

function read(cells: Record<string, string[]>) {
    const block = fromViz("T", printed(cells), { draw: "none" });
    if (block.type !== "table") throw new Error("expected a table");
    return {
        columns: block.columns.slice(1).map((c) => [c.title, c.kind]),
        rows: block.rows.map((r) => r.slice(1)),
        blanks: block.columns.slice(1).map((c) => c.blank),
    };
}

describe("fromViz", () => {
    it("reads printed counts, shares and money as numbers", () => {
        const { columns, rows } = read({ n: ["1,204"], p: ["42%"], m: ["$0.0123"] });
        expect(columns).toEqual([
            ["n", "number"],
            ["p", "percent"],
            ["m", "usd"],
        ]);
        expect(rows).toEqual([[1204, 0.42, 0.0123]]);
    });

    it("works a share out from its counts, not from the rounded text", () => {
        const { rows } = read({ v: ["33% (1 of 3)", "0% (0 of 0)"] });
        expect(rows[0]![0]).toMatchObject({ rate: 1 / 3, hits: 1, total: 3 });
        expect(rows[1]![0]).toMatchObject({ rate: null, total: 0 });
    });

    it("splits a count printed with its share into two columns", () => {
        const { columns, rows } = read({ Answers: ["42 (21%)", "0 (—)"] });
        expect(columns).toEqual([
            ["Answers", "number"],
            ["Answers, share", "percent"],
        ]);
        expect(rows).toEqual([
            [42, 0.21],
            [0, null],
        ]);
    });

    it("folds a range into the rate it belongs to", () => {
        const { columns, rows } = read({ Named: ["40%", "—"], Likely: ["30–51%", "—"] });
        expect(columns).toEqual([["Named", "rate"]]);
        expect(rows[0]![0]).toMatchObject({ rate: 0.4, low: 0.3, high: 0.51 });
        expect(rows[1]![0]).toBeNull();
    });

    it("keeps a word used in place of a number as the column's blank", () => {
        const { rows, blanks } = read({ Visits: ["12", "no log"] });
        expect(rows).toEqual([[12], [null]]);
        expect(blanks).toEqual(["no log"]);
    });

    it("never turns a small share into a missing one", () => {
        expect(read({ s: ["12%", "<1%"] }).rows).toEqual([["12%"], ["<1%"]]);
    });

    it("sends the table alone when there is nothing to draw", () => {
        expect(fromViz("T", printed({ n: [] }), { draw: { shape: "bars" } }).type).toBe("table");
        expect(fromViz("T", printed({ n: ["3"] }), { draw: { shape: "bars" } }).type).toBe("chart");
    });
});
