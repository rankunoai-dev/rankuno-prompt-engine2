/**
 * What a screen hands to `POST /api/export` (ADR 0038), and the few builders
 * every page uses to make it. A cell keeps the raw value and its column says
 * how to print it, so Excel gets a number and a page gets the same number as
 * the screen. The shapes come from the server's own schema.
 */
import type { Schemas } from "@/api/client";

export type ExportDocument = Schemas["ExportDocument"];
export type ExportBlock = ExportDocument["blocks"][number];
export type TableBlock = Schemas["TableBlock"];
export type ChartBlock = Schemas["ChartBlock"];
export type ColumnKind = Schemas["ColumnKind"];
export type Rate = Schemas["Rate"];
export type Cell = TableBlock["rows"][number][number];
export type FileFormat = Schemas["FileFormat"];

/** The server's own ceilings: past them it refuses the whole file. */
const MAX_ROWS = 20_000;
const MAX_LABEL = 400;
const MAX_TEXT = 32_000;
const MAX_FIGURES = 40;

const cut = (text: string, max: number) =>
    text.length > max ? `${text.slice(0, max - 1)}…` : text;
export const label = (text: string) => cut(text, MAX_LABEL);
const body = (text: string) => cut(text, MAX_TEXT);

/** One exported column over rows of type `R`. */
export interface Field<R> {
    title: string;
    value: (row: R) => Cell | undefined;
    /** Defaults to text. A percent is a fraction: 0.46, not 46. */
    kind?: ColumnKind;
    decimals?: number;
    /** What the column means, when its title cannot say it. */
    note?: string;
    /** Too wide or too detailed for a page: Excel and CSV only. */
    dataOnly?: boolean;
    /** What an unmeasured value prints as; never a zero. */
    blank?: string;
}

interface TableOptions {
    basis?: string | null;
    note?: string | null;
    empty?: string;
    /** How many rows exist when the screen holds only some. */
    total?: number;
}

const safeCell = (value: Cell | undefined): Cell => {
    if (value === undefined || value === null) return null;
    if (typeof value === "string") return body(value);
    if (typeof value === "number") return Number.isFinite(value) ? value : null;
    if (Array.isArray(value)) return value.map(body);
    return value;
};

export function table<R>(
    title: string,
    rows: readonly R[],
    columns: Field<R>[],
    options: TableOptions = {},
): TableBlock {
    const kept = rows.slice(0, MAX_ROWS);
    const total = Math.max(options.total ?? 0, rows.length);
    return {
        type: "table",
        title: label(title),
        basis: options.basis ? body(options.basis) : null,
        note: options.note ? body(options.note) : null,
        empty: options.empty ? body(options.empty) : null,
        columns: columns.map((c) => ({
            title: label(c.title),
            kind: c.kind ?? "text",
            decimals: c.decimals ?? 0,
            data_only: c.dataOnly ?? false,
            note: c.note ? label(c.note) : null,
            blank: c.blank ?? "—",
        })),
        rows: kept.map((row) => columns.map((c) => safeCell(c.value(row)))),
        total_rows: total > kept.length ? total : null,
    };
}

const DRAWABLE: ColumnKind[] = ["number", "percent", "usd", "rate"];

export interface ChartOptions {
    shape: Schemas["ChartShape"];
    /** Column indexes to draw. */
    series: { column: number; colour?: string | null }[];
    category?: number;
    rowColours?: (string | null)[];
    limit?: number;
}

/**
 * A drawing of a table's own columns. When nothing in it can be drawn (no row,
 * or no numeric column) the table goes out alone rather than an empty frame.
 */
export function chart(source: TableBlock, options: ChartOptions): ExportBlock {
    const series = options.series
        .filter((s) => DRAWABLE.includes(source.columns[s.column]?.kind ?? "text"))
        .slice(0, 12)
        .map((s) => ({ column: s.column, colour: hex(s.colour) }));
    if (!series.length || !source.rows.length) return source;
    return {
        type: "chart",
        shape: options.shape,
        table: source,
        category: options.category ?? 0,
        series,
        row_colours: (options.rowColours ?? []).slice(0, MAX_ROWS).map(hex),
        limit: options.limit ?? 15,
    };
}

export interface FigureInput {
    label: string;
    value: Cell | undefined;
    kind?: ColumnKind;
    decimals?: number;
    note?: string | null;
}

export function figures(title: string, items: FigureInput[], note?: string): ExportBlock[] {
    if (!items.length) return [];
    return [
        {
            type: "figures",
            title: label(title),
            note: note ? body(note) : null,
            items: items.slice(0, MAX_FIGURES).map((f) => ({
                label: label(f.label),
                value: safeCell(f.value),
                kind: f.kind ?? "number",
                decimals: f.decimals ?? 0,
                note: f.note ? body(f.note) : null,
            })),
        },
    ];
}

export function prose(
    title: string | null,
    paragraphs: (string | null | undefined | false)[],
    style: Schemas["ProseStyle"] = "body",
): ExportBlock[] {
    const kept = paragraphs.filter((p): p is string => !!p && !!p.trim()).map(body);
    return kept.length
        ? [{ type: "prose", title: title ? label(title) : null, style, paragraphs: kept }]
        : [];
}

export const heading = (title: string, intro?: string): ExportBlock => ({
    type: "heading",
    title: label(title),
    intro: intro ?? null,
});

/** A share with its counts and stored 95% range; `null` when nothing was measured. */
export function rate(
    value: number | null | undefined,
    counts: { hits?: number | null; total?: number | null } = {},
    range: { low?: number | null; high?: number | null } = {},
): Rate | null {
    if (value === null || value === undefined) return null;
    return {
        rate: value,
        hits: counts.hits ?? null,
        total: counts.total ?? null,
        low: range.low ?? null,
        high: range.high ?? null,
    };
}

export const link = (url: string | null | undefined, text?: string | null): Cell =>
    url ? { text: body(text || url), url: url.slice(0, 4000) } : null;

/**
 * Theme colours as hex. A file has no stylesheet, and is read on white paper,
 * so every role takes its light-mode value from `viz.css` and the theme.
 */
const LIGHT: Record<string, string> = {
    "--viz-client": "#1f5eff",
    "--ant-color-primary": "#1f5eff",
    "--viz-competitor": "#5b6474",
    "--viz-other": "#b8bfca",
    "--viz-ink": "#1f2430",
    "--viz-ink-2": "#5b6474",
    "--viz-track": "#e6e9ee",
    "--viz-s1": "#257de0",
    "--viz-s2": "#f47230",
    "--viz-s3": "#00b894",
    "--viz-s4": "#f2a600",
    "--viz-s5": "#ee7fac",
    "--viz-s6": "#008a17",
    "--viz-s7": "#6a4ce2",
    "--viz-s8": "#ec4647",
    "--ant-color-success": "#1a8f4d",
    "--ant-color-warning": "#b7791f",
    "--ant-color-error": "#c0392b",
};

export function hex(colour: string | null | undefined): string | null {
    if (!colour) return null;
    if (/^#[0-9a-f]{6}$/i.test(colour)) return colour;
    const name = colour.match(/^var\((--[\w-]+)\)$/)?.[1];
    return (name && LIGHT[name]) || null;
}
