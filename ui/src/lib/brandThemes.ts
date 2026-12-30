/**
 * Reading the themes view (ADR 0041). Every figure here is a count of stored
 * sentences; nothing is scored or weighted, so each list can be checked by
 * reading the sentences behind it.
 */
import type {
    BrandThemes,
    ThemeCoverage,
    ThemeRow,
    ThemeStatus,
    ThemeTally,
} from "@/api/endpoints";
import { counted } from "@/lib/brandView";

/** Themes listed under a heading; every theme is in the table. */
export const LISTED = 5;
/** Sentences quoted per theme under a heading; the file holds every one sent. */
export const QUOTES_SHOWN = 2;
/** Rivals drawn in the grid beside the client; every brand is in its table and the file. */
export const GRID_RIVALS = 7;

export const sentencesOf = (tally: ThemeTally): number =>
    tally.positive + tally.neutral + tally.negative;

/** Themes an analyst has not dismissed. */
export const shownThemes = (view: BrandThemes): ThemeRow[] =>
    view.themes.filter((t) => t.status !== "dismissed");

/** The brand a list reads: the one named, else the client. */
function reader(view: BrandThemes, brand?: string): (row: ThemeRow) => ThemeTally {
    const client = view.brands[0] ?? "";
    return (row) => tallyOf(row, brand ?? client, client);
}

/** Themes with a positive sentence about the brand, the most praised first. */
export function strengths(view: BrandThemes, brand?: string): ThemeRow[] {
    const of = reader(view, brand);
    return shownThemes(view)
        .filter((t) => of(t).positive > 0)
        .sort(
            (a, b) =>
                of(b).positive - of(a).positive ||
                of(a).negative - of(b).negative ||
                a.label.localeCompare(b.label),
        );
}

/** Themes with a negative sentence about the brand, the most criticised first. */
export function toImprove(view: BrandThemes, brand?: string): ThemeRow[] {
    const of = reader(view, brand);
    return shownThemes(view)
        .filter((t) => of(t).negative > 0)
        .sort(
            (a, b) =>
                of(b).negative - of(a).negative ||
                of(a).positive - of(b).positive ||
                a.label.localeCompare(b.label),
        );
}

/** Themes a rival is praised for that no sentence about the client touches. */
export function rivalOnly(view: BrandThemes): ThemeRow[] {
    const praise = (t: ThemeRow) => t.rivals.reduce((sum, r) => sum + r.positive, 0);
    return shownThemes(view)
        .filter((t) => sentencesOf(t.client) === 0 && praise(t) > 0)
        .sort((a, b) => praise(b) - praise(a) || a.label.localeCompare(b.label));
}

/** "6 positive, 4 negative, 2 neutral"; a kind with no sentence is left out. */
export function tallyText(tally: ThemeTally): string {
    const parts = [
        tally.positive ? `${tally.positive} positive` : "",
        tally.negative ? `${tally.negative} negative` : "",
        tally.neutral ? `${tally.neutral} neutral` : "",
    ].filter(Boolean);
    return parts.length ? parts.join(", ") : "no sentence";
}

/** One brand's sentences in one theme; zeros when it has none. */
export function tallyOf(row: ThemeRow, brand: string, client: string): ThemeTally {
    if (brand === client) return row.client;
    return (
        row.rivals.find((r) => r.brand === brand) ?? {
            brand,
            owner: "competitor",
            positive: 0,
            neutral: 0,
            negative: 0,
            answers: 0,
        }
    );
}

/**
 * The brands the grid draws: the client, then the rivals with the most
 * sentences in the themes shown. A rival with none has no row, and `hidden`
 * counts the rivals with sentences that were left to the table.
 */
export function gridBrands(
    view: BrandThemes,
    max = GRID_RIVALS,
): { drawn: string[]; hidden: number } {
    const client = view.brands[0] ?? "";
    const themes = shownThemes(view);
    const rivals = view.brands
        .slice(1)
        .map((brand) => ({
            brand,
            sentences: themes.reduce((sum, t) => sum + sentencesOf(tallyOf(t, brand, client)), 0),
        }))
        .filter((r) => r.sentences > 0)
        .sort((a, b) => b.sentences - a.sentences || a.brand.localeCompare(b.brand));
    return {
        drawn: [client, ...rivals.slice(0, max).map((r) => r.brand)].filter(Boolean),
        hidden: Math.max(0, rivals.length - max),
    };
}

/** The rivals praised in a theme: "CARR 3, LDI 1". */
export function praisedRivals(row: ThemeRow): string {
    return row.rivals
        .filter((r) => r.positive > 0)
        .map((r) => `${r.brand} ${r.positive}`)
        .join(", ");
}

export const STATUS_LABEL: Record<ThemeStatus, string> = {
    approved: "Approved",
    pending: "Not reviewed",
    dismissed: "Dismissed",
};

/** "7 scored sentences · 6 in a theme · 9 phrases, 1 not filed yet". */
export function coverageText(cover: ThemeCoverage): string {
    const phrases =
        counted(cover.phrases, "phrase") +
        (cover.unsorted ? `, ${cover.unsorted} not filed yet` : "");
    return [
        counted(cover.sentences, "scored sentence"),
        `${cover.in_themes} in a theme`,
        phrases,
    ].join(" · ");
}

/** Whether the scope holds a sentence in any theme that is shown. */
export const hasThemes = (view: BrandThemes): boolean =>
    shownThemes(view).some((t) => sentencesOf(t.client) > 0 || t.rivals.length > 0);
