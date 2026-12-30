import { fireEvent, render, screen, within } from "@testing-library/react";
import {
    ChartCard,
    DivergingBars,
    Donut,
    LineChart,
    OverlapChart,
    RateBars,
    comboLabel,
    countOverlap,
    niceTicks,
    orderEngines,
    overlapRows,
} from "@/components/viz";
import { flowLayout, squarify } from "./layout";
import { inkOn } from "./palette";
import { labelIndexes } from "./time";

describe("labelIndexes", () => {
    it("prints every label when they fit", () => {
        expect(labelIndexes(0, 500)).toEqual([]);
        expect(labelIndexes(4, 500)).toEqual([0, 1, 2, 3]);
    });

    it("always prints the last label and drops the one before it when they would touch", () => {
        // 12 points over 300px: 9 and 11 are 55px apart, closer than one label
        expect(labelIndexes(12, 300)).toEqual([0, 3, 6, 11]);
        // with room between them both stay
        expect(labelIndexes(12, 330)).toEqual([0, 3, 6, 9, 11]);
    });
});

describe("inkOn", () => {
    it("picks the ink with the higher contrast", () => {
        expect(inkOn("#ffffff")).toBe("#0b0b0b");
        expect(inkOn("#0b0b0b")).toBe("#ffffff");
        expect(inkOn("#1f5eff")).toBe("#ffffff");
        // a mid-tone orange: black reads better, though the fill is not light
        expect(inkOn("#eb6834")).toBe("#0b0b0b");
        expect(inkOn("rgb(235, 104, 52)")).toBe("#0b0b0b");
    });
});

describe("DivergingBars", () => {
    const colors = { negative: "#a00", neutral: "#888", positive: "#0a0" };
    const row = {
        key: "a",
        label: "Acme",
        labelText: "Acme",
        negative: 1,
        neutral: 1,
        positive: 2,
    };

    it("prints the shares it is given, not the shares of its counts", () => {
        render(
            <DivergingBars
                unit="sentences"
                colors={colors}
                rows={[{ ...row, shares: { negative: 0.4, neutral: 0.35, positive: 0.25 } }]}
            />,
        );
        // 1 of 4 is 25%: the label says what the server said instead
        expect(screen.getByLabelText("Acme, negative 40%")).toBeInTheDocument();
        expect(screen.getByLabelText("Acme, neutral 35%")).toBeInTheDocument();
        expect(screen.getByLabelText("Acme, positive 25%")).toBeInTheDocument();
        expect(screen.getByText("40%")).toBeInTheDocument();
    });

    it("falls back to the shares of its counts when it is given none", () => {
        render(<DivergingBars unit="sentences" colors={colors} rows={[row]} />);
        expect(screen.getByLabelText("Acme, negative 25%")).toBeInTheDocument();
        expect(screen.getByLabelText("Acme, positive 50%")).toBeInTheDocument();
    });
});

describe("set arithmetic", () => {
    const order = ["A", "B", "C"];

    it("counts each item in exactly one combination and keeps the empty ones apart", () => {
        const overlap = countOverlap(
            [["A"], ["A", "B"], ["B", "A"], [], ["C", "A", "B"], []],
            order,
        );
        expect(overlap.total).toBe(6);
        expect(overlap.none).toBe(2);
        expect(overlap.combos.map((c) => [c.key, c.count])).toEqual([
            ["A+B", 2],
            ["A", 1],
            ["A+B+C", 1],
        ]);
        // per set counts include the overlaps
        expect(overlap.perSet).toEqual({ A: 4, B: 3, C: 1 });
        const inSets = overlap.combos.reduce((sum, c) => sum + c.count, 0);
        expect(inSets + overlap.none).toBe(overlap.total);
    });

    it("ignores a set nobody asked about", () => {
        const overlap = countOverlap([["Z"], ["A", "Z"]], order);
        expect(overlap.none).toBe(1);
        expect(overlap.combos).toEqual([{ key: "A", sets: ["A"], count: 1 }]);
    });

    it("names a combination the way a reader would say it", () => {
        const name = (s: string) => s.toLowerCase();
        expect(comboLabel(["A"], order, name)).toBe("a only");
        expect(comboLabel(["A", "C"], order, name)).toBe("a and c");
        expect(comboLabel(["A", "B", "C"], order, name)).toBe("All three");
        expect(comboLabel(["A", "B"], ["A", "B"], name)).toBe("a and b");
    });
});

describe("layout arithmetic", () => {
    it("fills the rectangle with tiles in proportion to their values", () => {
        const values = [6, 3, 2, 1, 0];
        const boxes = squarify(values, 400, 200);
        const area = boxes.reduce((sum, b) => sum + b.w * b.h, 0);
        expect(area).toBeCloseTo(400 * 200, 3);
        boxes.forEach((b, i) => {
            expect(b.w * b.h).toBeCloseTo((values[i]! / 12) * 400 * 200, 3);
            expect(b.x).toBeGreaterThanOrEqual(-1e-6);
            expect(b.x + b.w).toBeLessThanOrEqual(400 + 1e-6);
            expect(b.y + b.h).toBeLessThanOrEqual(200 + 1e-6);
        });
    });

    it("draws nothing for an empty or zero set", () => {
        expect(squarify([], 100, 100)).toEqual([]);
        expect(squarify([0, 0], 100, 100).every((b) => b.w === 0 && b.h === 0)).toBe(true);
    });

    it("keeps both flow columns at the same total", () => {
        const layout = flowLayout(
            ["l1", "l2"],
            ["r1", "r2"],
            [
                { from: "l1", to: "r1", value: 5 },
                { from: "l1", to: "r2", value: 3 },
                { from: "l2", to: "r2", value: 2 },
                { from: "l2", to: "gone", value: 9 },
            ],
            200,
        );
        const sum = (bars: { total: number }[]) => bars.reduce((s, b) => s + b.total, 0);
        expect(sum(layout.left)).toBe(10);
        expect(sum(layout.right)).toBe(10);
        expect(layout.ribbons).toHaveLength(3);
    });
});

describe("axes and order", () => {
    it("picks round ticks that reach the largest value", () => {
        expect(niceTicks(1)).toEqual([0, 0.25, 0.5, 0.75, 1]);
        const ticks = niceTicks(87);
        expect(ticks[0]).toBe(0);
        expect(ticks[ticks.length - 1]).toBeGreaterThanOrEqual(87);
        expect(niceTicks(0)).toEqual([0, 1]);
    });

    it("lists platforms in one fixed order, unknown ones last", () => {
        expect(orderEngines(["GEMINI", "NEW_ONE", "CHATGPT_SEARCH", "GOOGLE_AI_OVERVIEW"])).toEqual(
            ["GOOGLE_AI_OVERVIEW", "CHATGPT_SEARCH", "GEMINI", "NEW_ONE"],
        );
    });
});

describe("chart components", () => {
    const table = {
        rowKey: (r: { k: string }) => r.k,
        rows: [{ k: "one" }],
        columns: [{ title: "Key", key: "k", render: (r: { k: string }) => `row ${r.k}` }],
    };

    it("offers the same figures as a table", () => {
        render(
            <ChartCard title="A chart" label="What it shows" basis="3 answers" table={table}>
                <span>the drawing</span>
            </ChartCard>,
        );
        expect(screen.getByRole("group", { name: "What it shows" })).toBeInTheDocument();
        expect(screen.getByText("the drawing")).toBeInTheDocument();
        fireEvent.click(screen.getByRole("button", { name: "Table view" }));
        expect(screen.getByText("row one")).toBeInTheDocument();
        expect(screen.queryByText("the drawing")).not.toBeInTheDocument();
        fireEvent.click(screen.getByRole("button", { name: "Chart view" }));
        expect(screen.getByText("the drawing")).toBeInTheDocument();
    });

    it("says why there is nothing to draw, and hides the caveat with the chart", () => {
        render(
            <ChartCard
                title="A chart"
                label="What it shows"
                empty="Not measured yet."
                note="A caveat"
                table={{ ...table, rows: [] }}
            >
                <span>the drawing</span>
            </ChartCard>,
        );
        expect(screen.getByText("Not measured yet.")).toBeInTheDocument();
        expect(screen.queryByText("the drawing")).not.toBeInTheDocument();
        expect(screen.queryByText("A caveat")).not.toBeInTheDocument();
        expect(screen.queryByRole("button", { name: "Table view" })).not.toBeInTheDocument();
    });

    it("states a rate with the range stored beside it, and no range when none is stored", () => {
        render(
            <RateBars
                rows={[
                    {
                        key: "a",
                        label: "Alpha",
                        labelText: "Alpha",
                        color: "#000",
                        bars: [
                            { name: "Cited", value: 0.46, low: 0.4, high: 0.52 },
                            { name: "Named", value: 0.7 },
                        ],
                    },
                ]}
            />,
        );
        expect(screen.getByLabelText("Alpha, cited 46% · likely 40–52%")).toBeInTheDocument();
        expect(screen.getByLabelText("Alpha, named 70%")).toBeInTheDocument();
    });

    it("draws circles for three sets and rows for four, with the same counts", () => {
        const sets = ["A", "B", "C", "D"].map((k) => ({ key: k, label: k, color: "#000" }));
        const three = countOverlap([["A"], ["A", "B"], ["A", "B", "C"], []], ["A", "B", "C"]);
        const { container, unmount } = render(
            <OverlapChart sets={sets.slice(0, 3)} overlap={three} unit="prompts" />,
        );
        expect(container.querySelectorAll("svg > circle")).toHaveLength(3);
        expect(screen.getByLabelText("A only: 1 prompts (25%)")).toBeInTheDocument();
        expect(screen.getByLabelText("All three: 1 prompts (25%)")).toBeInTheDocument();
        // an empty region still prints its zero
        expect(screen.getByLabelText("B and C: 0 prompts (0%)")).toBeInTheDocument();
        unmount();

        const four = countOverlap([["A", "D"], ["A", "D"], ["B"]], ["A", "B", "C", "D"]);
        const second = render(<OverlapChart sets={sets} overlap={four} unit="prompts" />);
        expect(second.container.querySelector("svg")).toBeNull();
        expect(screen.getByLabelText("A and D: 2 prompts")).toBeInTheDocument();
        expect(overlapRows(sets, four, "None").map((r) => [r.label, r.count])).toEqual([
            ["A and D", 2],
            ["B only", 1],
            ["None", 0],
        ]);
    });

    it("gives each donut part its count and share of the whole", () => {
        render(
            <Donut
                unit="pairs"
                slices={[
                    { key: "a", label: "Present", value: 3, color: "#000" },
                    { key: "b", label: "Absent", value: 1, color: "#111" },
                    { key: "c", label: "Empty", value: 0, color: "#222" },
                ]}
            />,
        );
        expect(screen.getByLabelText("Present: 3 of 4 pairs (75%)")).toBeInTheDocument();
        expect(screen.getByLabelText("Absent: 1 of 4 pairs (25%)")).toBeInTheDocument();
        expect(screen.queryByText("Empty")).not.toBeInTheDocument();
    });

    it("breaks a line where a point was not measured instead of drawing zero", () => {
        const { container } = render(
            <LineChart
                labels={["w1", "w2", "w3", "w4"]}
                format={(v) => `${Math.round(v * 100)}%`}
                max={1}
                series={[
                    { key: "s", label: "Series", color: "#000", values: [0.2, null, 0.4, 0.5] },
                ]}
            />,
        );
        const svg = container.querySelector("svg")!;
        // one path per unbroken run: [w1] and [w3, w4]
        expect(svg.querySelectorAll("g[aria-hidden] > path")).toHaveLength(2);
        expect(svg.querySelectorAll("g[aria-hidden] > circle")).toHaveLength(3);
        const hit = within(container).getByLabelText("w2");
        expect(hit).toBeInTheDocument();
        expect(within(container).getByLabelText("w3 · Series 40%")).toBeInTheDocument();
    });
});
