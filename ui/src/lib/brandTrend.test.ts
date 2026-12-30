import type { BrandTrend, TrendBrand, TrendChange } from "@/api/endpoints";
import fixture from "@/mocks/fixtures/brand_trend.json";
import {
    MAX_RIVALS,
    anyValue,
    cellText,
    changeLabel,
    changeText,
    drawnBrands,
    hasTrend,
    linesOf,
    periodLabel,
    pointBasis,
    pointLabel,
    rangeOf,
    spanText,
    thinlyScored,
    valueOf,
    weekBounds,
} from "./brandTrend";

const trend = fixture as unknown as BrandTrend;
const brand = (name: string) => trend.brands.find((b) => b.brand === name)!;
const day = (d: Date) => d.toISOString().slice(0, 10);
const GAP = 2;

describe("a period in words", () => {
    it("names a week by its number and its days", () => {
        expect(periodLabel("2026-W37")).toBe("Week 37 · 7–13 Sep 2026");
        expect(periodLabel("2026-W36")).toBe("Week 36 · 31 Aug – 6 Sep 2026");
        // Week 1 is the week holding 4 January, so it can start in December.
        expect(periodLabel("2026-W01")).toBe("Week 1 · 29 Dec 2025 – 4 Jan 2026");
    });

    it("gives every week the first and last day the server gives it", () => {
        for (const point of trend.points) {
            const [monday, sunday] = weekBounds(point.key)!;
            expect([day(monday), day(sunday)]).toEqual([point.start, point.end]);
        }
        expect(weekBounds("2026-12")).toBeNull();
        expect(weekBounds("2026-W00")).toBeNull();
    });

    it("names a month, every run, and a span of days", () => {
        expect(periodLabel("2026-12")).toBe("December 2026");
        expect(periodLabel("all")).toBe("All runs");
        expect(periodLabel("2026-12-01..2026-12-14")).toBe("1–14 Dec 2026");
        expect(periodLabel("2026-12-05..2026-12-05")).toBe("5 Dec 2026");
        expect(periodLabel("2026-12-01..")).toBe("From 1 Dec 2026");
        expect(periodLabel("..2026-12-14")).toBe("Up to 14 Dec 2026");
    });

    it("prints what it cannot read as it came", () => {
        expect(periodLabel("2026-13")).toBe("2026-13");
        expect(periodLabel("2026-02-31..")).toBe("2026-02-31..");
        expect(periodLabel("soon")).toBe("soon");
    });

    it("names a month or a year twice only where it changes", () => {
        const at = (y: number, m: number, d: number) => new Date(Date.UTC(y, m - 1, d));
        expect(spanText(at(2026, 11, 30), at(2026, 12, 6))).toBe("30 Nov – 6 Dec 2026");
        expect(spanText(at(2026, 12, 28), at(2027, 1, 3))).toBe("28 Dec 2026 – 3 Jan 2027");
    });

    it("labels a point by the Monday of its week, or by its month", () => {
        const newest = trend.points.at(-1)!;
        expect(pointLabel(newest, "week")).toBe("7 Sep");
        expect(pointLabel(newest, "week", true)).toBe("7 Sep 2026");
        expect(pointLabel({ key: "2026-09", start: "2026-09-01" }, "month")).toBe("Sep 2026");
        expect(pointLabel({ key: "2026-W37", start: "" }, "week")).toBe("2026-W37");
    });
});

describe("the lines", () => {
    it("keeps a period nobody ran in as a gap, never a zero", () => {
        const lines = linesOf(drawnBrands(trend, null), "named");
        expect(lines[0]!.values).toEqual([0.3125, 0.375, null, 0.4375, 0.4583, 0.5]);
        for (const metric of ["named", "share", "order", "favourable", "cited"] as const)
            for (const line of linesOf(trend.brands, metric)) expect(line.values[GAP]).toBeNull();
    });

    it("keeps a real zero: a brand no answer named that week", () => {
        const first = brand("Ivalua").points[0];
        expect(valueOf(first, "named")).toBe(0);
        expect(valueOf(first, "share")).toBe(0);
        // Never named, so it has no place to report; that is not place zero.
        expect(valueOf(first, "order")).toBeNull();
        expect(cellText(first, "named")).toBe("0% (0 of 16)");
        expect(cellText(first, "order")).toBe("—");
    });

    it("leaves unscored sentences out instead of drawing a zero", () => {
        const [coupa, ariba] = linesOf([brand("Coupa"), brand("SAP Ariba")], "favourable");
        expect(coupa!.values).toEqual([null, null, null, null, 0.6667, 0.75]);
        expect(ariba!.values.every((v) => v === null)).toBe(true);
        expect(anyValue([ariba!])).toBe(false);
        expect(anyValue([coupa!, ariba!])).toBe(true);
        expect(cellText(brand("SAP Ariba").points[5], "favourable")).toBe("not scored");
    });

    it("names the brands whose favourable share rests on a few sentences", () => {
        // GEP has 5 to 11 scored sentences a week and Coupa 3 or 4; the others have none.
        expect(thinlyScored(trend.brands, 10)).toEqual(["GEP", "Coupa"]);
        expect(thinlyScored(trend.brands, 4)).toEqual(["Coupa"]);
        expect(thinlyScored(trend.brands, 3)).toEqual([]);
    });

    it("gives the client's rates their range, and nobody else's", () => {
        const [own, rival] = linesOf(drawnBrands(trend, null), "named");
        expect(own!.low![5]).toBeCloseTo(0.3143, 4);
        expect(own!.high![5]).toBeCloseTo(0.6857, 4);
        expect(own!.low![GAP]).toBeNull();
        expect(rival!.low).toBeUndefined();
        // A share and a place carry no range, so no band is drawn for them.
        expect(linesOf(drawnBrands(trend, null), "share")[0]!.low).toBeUndefined();
        expect(rangeOf(brand("GEP").points[5], "order")).toBeNull();
        expect(rangeOf(null, "named")).toBeNull();
    });

    it("draws the client and the most named rivals until the reader picks", () => {
        const names = (picked: string[] | null) => drawnBrands(trend, picked).map((b) => b.brand);
        expect(names(null)).toEqual(["GEP", "Coupa", "SAP Ariba", "Ivalua"]);
        expect(names(["Ivalua", "Coupa"])).toEqual(["GEP", "Coupa", "Ivalua"]);
        expect(names([])).toEqual(["GEP"]);
    });

    it("never draws more rivals than the palette has colours for", () => {
        const rivals: TrendBrand[] = Array.from({ length: 12 }, (_, i) => ({
            ...brand("Coupa"),
            brand: `Rival ${i + 1}`,
        }));
        const crowded = { ...trend, brands: [brand("GEP"), ...rivals] };
        expect(drawnBrands(crowded, null)).toHaveLength(5);
        const all = drawnBrands(
            crowded,
            rivals.map((r) => r.brand),
        );
        expect(all).toHaveLength(MAX_RIVALS + 1);
        expect(all[0]!.owner).toBe("client");
    });
});

describe("what a point says", () => {
    it("prints each figure with its counts", () => {
        const newest = brand("GEP").points[5];
        expect(cellText(newest, "named")).toBe("50% (12 of 24)");
        expect(cellText(newest, "share")).toBe("33.3%");
        expect(cellText(newest, "order")).toBe("1.5");
        expect(cellText(newest, "favourable")).toBe("64% (7 of 11)");
        expect(cellText(newest, "cited")).toBe("29% (7 of 24)");
        expect(cellText(brand("GEP").points[GAP], "named")).toBe("—");
    });

    it("says what a period counted, or that nobody ran", () => {
        expect(pointBasis(trend.points[5]!)).toBe("24 answers · 6 questions · 3 platforms");
        expect(pointBasis(trend.points[GAP]!)).toBe("no run");
    });

    it("names what changed from the period before", () => {
        const change = trend.changes[0]!;
        expect(changeText(change)).toBe("2 questions added; Perplexity added");
        expect(changeLabel(change)).toBe("Scope changed");
        const questions: TrendChange = {
            index: 1,
            prompts_added: 0,
            prompts_removed: 1,
            engines_added: [],
            engines_removed: [],
        };
        expect(changeText(questions)).toBe("1 question dropped");
        expect(changeLabel(questions)).toBe("Questions changed");
        const engines = {
            ...questions,
            prompts_removed: 0,
            engines_removed: ["GOOGLE_AI_OVERVIEW"],
        };
        expect(changeText(engines)).toBe("Google AIO dropped");
        expect(changeLabel(engines)).toBe("Platforms changed");
    });

    it("needs two periods with a run before it calls anything a trend", () => {
        expect(hasTrend(trend)).toBe(true);
        const one = { ...trend, points: trend.points.slice(1, 3) };
        expect(hasTrend(one)).toBe(false);
        expect(hasTrend({ ...trend, points: [] })).toBe(false);
    });
});
