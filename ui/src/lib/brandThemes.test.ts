import type { BrandThemes, ThemeRow, ThemeTally } from "@/api/endpoints";
import fixture from "@/mocks/fixtures/brand_themes.json";
import {
    GRID_RIVALS,
    LISTED,
    QUOTES_SHOWN,
    STATUS_LABEL,
    coverageText,
    gridBrands,
    hasThemes,
    praisedRivals,
    rivalOnly,
    sentencesOf,
    shownThemes,
    strengths,
    tallyOf,
    tallyText,
    toImprove,
} from "./brandThemes";

const view = fixture as unknown as BrandThemes;
const labels = (rows: ThemeRow[]) => rows.map((t) => t.label);
const theme = (key: string) => view.themes.find((t) => t.theme_key === key)!;
const tally = (positive: number, neutral: number, negative: number): ThemeTally => ({
    brand: "GEP",
    owner: "client",
    positive,
    neutral,
    negative,
    answers: positive + neutral + negative,
});
const row = (label: string, client: ThemeTally, more: Partial<ThemeRow> = {}): ThemeRow => ({
    theme_key: label.toLowerCase(),
    label,
    status: "approved",
    phrases: 1,
    top_phrases: [],
    client,
    rivals: [],
    quotes: [],
    ...more,
});
const made = (themes: ThemeRow[]): BrandThemes => ({ ...view, themes });

describe("the lists a themes view is read through", () => {
    it("keeps a dismissed theme out of every list, whatever is said under it", () => {
        expect(labels(shownThemes(view))).toEqual(["Integration", "Ease of use", "Pricing"]);
        expect(sentencesOf(theme("location").client)).toBe(2);
        for (const list of [strengths(view), toImprove(view), rivalOnly(view)]) {
            expect(labels(list)).not.toContain("Location");
        }
    });

    it("orders strengths by praise and areas to improve by criticism", () => {
        expect(labels(strengths(view))).toEqual(["Integration", "Ease of use"]);
        expect(labels(toImprove(view))).toEqual(["Ease of use", "Integration"]);
    });

    it("breaks a tie on the other tone, then on the name", () => {
        const tied = made([
            row("Support", tally(3, 0, 2)),
            row("Reporting", tally(3, 0, 1)),
            row("Analytics", tally(3, 0, 1)),
        ]);
        // The same praise: the least criticised first, then by name.
        expect(labels(strengths(tied))).toEqual(["Analytics", "Reporting", "Support"]);
        const criticised = made([
            row("Support", tally(4, 0, 2)),
            row("Reporting", tally(1, 0, 2)),
            row("Analytics", tally(1, 0, 2)),
        ]);
        expect(labels(toImprove(criticised))).toEqual(["Analytics", "Reporting", "Support"]);
    });

    it("reads the same lists for a rival from that rival's own sentences", () => {
        expect(labels(strengths(view, "Coupa"))).toEqual(["Ease of use", "Integration", "Pricing"]);
        expect(labels(toImprove(view, "Coupa"))).toEqual(["Pricing", "Integration"]);
        expect(labels(strengths(view, "Ivalua"))).toEqual(["Pricing"]);
        expect(toImprove(view, "Ivalua")).toEqual([]);
        // Naming the client is the same as naming nobody.
        expect(strengths(view, "GEP")).toEqual(strengths(view));
    });

    it("lists what rivals are praised for where nothing is said of the client", () => {
        expect(labels(rivalOnly(view))).toEqual(["Pricing"]);
        expect(praisedRivals(theme("pricing"))).toBe("Coupa 3, Ivalua 2");
        // A rival only criticised there is not a reason to list the theme.
        const criticised = made([
            row("Support", tally(0, 0, 0), {
                rivals: [{ ...tally(0, 0, 2), brand: "Coupa", owner: "competitor" }],
            }),
        ]);
        expect(rivalOnly(criticised)).toEqual([]);
        expect(praisedRivals(criticised.themes[0]!)).toBe("");
    });
});

describe("the brands the grid draws", () => {
    it("puts the client first, then the rivals most talked about in the themes shown", () => {
        // Coupa has 15 sentences in the three themes shown, SAP Ariba 3, Ivalua 2.
        expect(gridBrands(view)).toEqual({
            drawn: ["GEP", "Coupa", "SAP Ariba", "Ivalua"],
            hidden: 0,
        });
        expect(gridBrands(view, 1)).toEqual({ drawn: ["GEP", "Coupa"], hidden: 2 });
    });

    it("gives a rival with no sentence in a theme no row, and does not count it as left out", () => {
        const wider = { ...view, brands: [...view.brands, "Jaggaer"] };
        expect(gridBrands(wider).drawn).not.toContain("Jaggaer");
        expect(gridBrands(wider, 3).hidden).toBe(0);
        // The client keeps its row even where nothing is said of it.
        expect(gridBrands(made([theme("pricing")])).drawn).toEqual(["GEP", "Coupa", "Ivalua"]);
        expect([GRID_RIVALS, QUOTES_SHOWN]).toEqual([7, 2]);
    });
});

describe("a tally in words", () => {
    it("names each tone that has a sentence, and says so when none has", () => {
        expect(tallyText(theme("integration").client)).toBe("6 positive, 2 negative, 1 neutral");
        expect(tallyText(tally(0, 2, 0))).toBe("2 neutral");
        expect(tallyText(tally(0, 0, 0))).toBe("no sentence");
    });

    it("gives a brand with no sentence in a theme zeros, not a missing row", () => {
        const integration = theme("integration");
        expect(tallyOf(integration, "GEP", "GEP")).toBe(integration.client);
        expect(tallyOf(integration, "Coupa", "GEP").positive).toBe(4);
        const none = tallyOf(integration, "Ivalua", "GEP");
        expect(none).toMatchObject({ brand: "Ivalua", positive: 0, neutral: 0, negative: 0 });
        expect(sentencesOf(none)).toBe(0);
    });
});

describe("what the scope holds", () => {
    it("says how many sentences were scored, how many fall in a theme, and what is not filed", () => {
        expect(coverageText(view.coverage)).toBe(
            "41 scored sentences · 30 in a theme · 14 phrases, 2 not filed yet",
        );
        expect(
            coverageText({ ...view.coverage, sentences: 1, in_themes: 1, phrases: 1, unsorted: 0 }),
        ).toBe("1 scored sentence · 1 in a theme · 1 phrase");
    });

    it("has nothing to draw when only a dismissed theme holds a sentence", () => {
        expect(hasThemes(view)).toBe(true);
        expect(hasThemes(made([theme("location")]))).toBe(false);
        expect(hasThemes(made([row("Support", tally(0, 0, 0))]))).toBe(false);
        expect(hasThemes(made([]))).toBe(false);
    });

    it("names each review state in plain words", () => {
        expect(STATUS_LABEL).toEqual({
            approved: "Approved",
            pending: "Not reviewed",
            dismissed: "Dismissed",
        });
        expect(LISTED).toBe(5);
    });
});
