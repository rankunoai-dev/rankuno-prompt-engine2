/**
 * A chart card's table view as an exported table. The card already prints
 * every value it draws, so the file is read from those same cells: "42 (21%)"
 * becomes a count and a share, "3 of 8 (38%)" a rate with its base. Reading
 * them once here keeps forty charts from each describing their numbers twice.
 */
import { isValidElement, type ReactNode } from "react";
import type { VizTable } from "@/components/viz/Frame";
import {
    chart,
    table,
    type Cell,
    type ChartOptions,
    type Field,
    type ColumnKind,
    type ExportBlock,
    type TableBlock,
} from "./doc";

/** How a card is drawn on paper. `none` sends its table alone. */
export interface ChartExport<R> {
    shape: ChartOptions["shape"];
    /** Keys of the columns to draw; every measured column when left out. */
    series?: string[];
    /** Column key → colour, for the series. */
    colours?: Record<string, string>;
    /** One colour per bar or slice instead of per series. */
    rowColour?: (row: R) => string | undefined;
    /** Key of the column naming each bar; the first when left out. */
    category?: string;
    limit?: number;
}

interface Parsed {
    kind: ColumnKind;
    decimals: number;
    /** One value, or two when the text held a count and its share. */
    cells: Cell[];
}

const BLANK = new Set(["", "—", "·", "n/a"]);
const N = String.raw`[+−-]?[\d,]+(?:\.\d+)?`;
const P = String.raw`-?\d+(?:\.\d+)?`;
const NUMBER = new RegExp(`^#?(${N})$`);
const PERCENT = new RegExp(`^(${P})%$`);
const MONEY = /^\$(-?[\d,]+(?:\.\d+)?)$/;
const COUNT_SHARE = new RegExp(`^(${N}) \\((${P}|—)%?\\)$`);
const OF_THEN_SHARE = new RegExp(`^(${N}) of (${N})(?: \\((${P})%\\))?$`);
const SHARE_THEN_OF = new RegExp(`^(${P})% \\((${N}) of (${N})\\)$`);
const SHARE_RANGE = new RegExp(
    `^(${P})%(?:,? \\(?likely (${P})–(${P})%\\)?)?(?: · (${N}) answers)?$`,
);
const RANGE = new RegExp(`^(${P})–(${P})%$`);

const toNumber = (text: string) => Number(text.replace(/,/g, "").replace("−", "-"));
const places = (text: string) => text.split(".")[1]?.length ?? 0;
const share = (text: string) => toNumber(text) / 100;

/** The words a cell shows. */
export function textOf(node: ReactNode): string {
    if (node === null || node === undefined || typeof node === "boolean") return "";
    if (typeof node === "string" || typeof node === "number") return String(node);
    if (Array.isArray(node)) return node.map(textOf).join("");
    if (isValidElement<{ children?: ReactNode }>(node)) return textOf(node.props.children);
    return "";
}

function parse(text: string): Parsed | null {
    let m = text.match(NUMBER);
    if (m) return { kind: "number", decimals: places(m[1]!), cells: [toNumber(m[1]!)] };
    m = text.match(PERCENT);
    if (m) return { kind: "percent", decimals: places(m[1]!), cells: [share(m[1]!)] };
    m = text.match(MONEY);
    if (m) return { kind: "usd", decimals: places(m[1]!), cells: [toNumber(m[1]!)] };
    m = text.match(OF_THEN_SHARE);
    if (m) return rateCell(toNumber(m[1]!), toNumber(m[2]!));
    m = text.match(SHARE_THEN_OF);
    if (m) return rateCell(toNumber(m[2]!), toNumber(m[3]!));
    m = text.match(COUNT_SHARE);
    if (m)
        return {
            kind: "number",
            decimals: 0,
            cells: [toNumber(m[1]!), m[2] === "—" ? null : share(m[2]!)],
        };
    m = text.match(SHARE_RANGE);
    if (m)
        return {
            kind: "rate",
            decimals: 0,
            cells: [
                {
                    rate: share(m[1]!),
                    hits: null,
                    total: m[4] ? toNumber(m[4]) : null,
                    low: m[2] ? share(m[2]) : null,
                    high: m[3] ? share(m[3]) : null,
                },
            ],
        };
    return null;
}

/** The share is worked out again from the counts: the text had rounded it. */
const rateCell = (hits: number, total: number): Parsed => ({
    kind: "rate",
    decimals: 0,
    cells: [{ rate: total ? hits / total : null, hits, total, low: null, high: null }],
});

interface ReadColumn {
    key: string;
    col: Omit<Field<number>, "value">;
    cells: Cell[];
}

/** One screen column as one or two exported ones. */
function readColumn(key: string, title: string, texts: string[], numeric: boolean): ReadColumn[] {
    const asText = (): ReadColumn[] => [
        { key, col: { title }, cells: texts.map((t) => (BLANK.has(t) ? null : t)) },
    ];
    if (!numeric) return asText();
    const parsed = texts.map((t) => (BLANK.has(t) ? null : parse(t)));
    // A word standing where a number would ("no log") is this column's blank.
    const words = new Set(texts.filter((t, i) => !BLANK.has(t) && !parsed[i]));
    // "<1%" is a small share, not a missing one: keep such a column as its text.
    if ([...words].some((w) => /\d/.test(w))) return asText();
    const read = parsed.filter((p): p is Parsed => !!p);
    if (words.size > 1 || !read.length) return asText();
    const kinds = new Set(read.map((p) => p.kind));
    // "46%" beside "46%, likely 30–61%" is one rate column, some rows without a range.
    if (kinds.size === 2 && kinds.has("rate") && kinds.has("percent")) {
        for (const p of read) {
            if (p.kind !== "percent") continue;
            p.kind = "rate";
            p.cells = [
                { rate: p.cells[0] as number, hits: null, total: null, low: null, high: null },
            ];
        }
    } else if (kinds.size > 1) return asText();
    const paired = read.some((p) => p.cells.length === 2);
    const blank = [...words][0];
    const main: ReadColumn = {
        key,
        col: {
            title,
            kind: read[0]!.kind,
            decimals: Math.max(...read.map((p) => p.decimals)),
            blank,
        },
        cells: parsed.map((p) => p?.cells[0] ?? null),
    };
    if (!paired) return [main];
    return [
        main,
        {
            key: `${key}%`,
            col: { title: `${title}, share`, kind: "percent", blank },
            cells: parsed.map((p) => p?.cells[1] ?? null),
        },
    ];
}

/** Folds a "Likely" column into the rate before it, so the two never part. */
function foldRanges(columns: ReadColumn[], texts: Map<string, string[]>): ReadColumn[] {
    const out: ReadColumn[] = [];
    for (const column of columns) {
        const before = out[out.length - 1];
        if (column.col.title !== "Likely" || !before) {
            out.push(column);
            continue;
        }
        const ranges = (texts.get(column.key) ?? []).map((t) => t.match(RANGE));
        const kind = before.col.kind;
        if (kind !== "percent" && kind !== "rate") {
            out.push(column);
            continue;
        }
        before.col = { ...before.col, kind: "rate" };
        before.cells = before.cells.map((cell, i) => {
            const base = typeof cell === "number" ? { rate: cell } : (cell as object | null);
            if (!base) return null;
            const range = ranges[i];
            return {
                rate: null,
                hits: null,
                total: null,
                ...base,
                low: range ? share(range[1]!) : null,
                high: range ? share(range[2]!) : null,
            };
        });
    }
    return out;
}

export function fromViz<R>(
    title: string,
    view: VizTable<R>,
    options: {
        basis?: string;
        note?: string;
        empty?: string;
        draw?: ChartExport<R> | "none";
    } = {},
): ExportBlock {
    const texts = new Map<string, string[]>();
    const read: ReadColumn[] = [];
    for (const c of view.columns) {
        if (c.value) {
            const value = c.value;
            read.push({
                key: c.key,
                col: { title: c.title, kind: c.kind, decimals: c.decimals },
                cells: view.rows.map((row) => value(row) ?? null),
            });
            continue;
        }
        const column = view.rows.map((row) => textOf(c.render(row)).trim());
        texts.set(c.key, column);
        read.push(...readColumn(c.key, c.title, column, c.align === "right"));
    }
    const columns = foldRanges(read, texts);
    const block: TableBlock = table(
        title,
        view.rows.map((_, i) => i),
        columns.map((c) => ({ ...c.col, value: (i: number) => c.cells[i] })),
        { basis: options.basis, note: options.note, empty: options.empty },
    );
    const draw = options.draw;
    if (draw === "none") return block;
    const at = (key: string) => columns.findIndex((c) => c.key === key);
    const { rowColour } = draw ?? {};
    return chart(block, {
        shape: draw?.shape ?? "bars",
        category: draw?.category ? Math.max(0, at(draw.category)) : 0,
        series: (draw?.series ?? measured(columns)).map((key) => ({
            column: at(key),
            colour: draw?.colours?.[key],
        })),
        rowColours: rowColour ? view.rows.map((row) => rowColour(row) ?? null) : undefined,
        limit: draw?.limit,
    });
}

/** What to draw when a card does not say: its shares, else its first count. */
function measured(columns: ReadColumn[]): string[] {
    const shares = columns.filter((c) => c.col.kind === "percent" || c.col.kind === "rate");
    const picked = shares.length
        ? shares
        : columns.filter((c) => c.col.kind === "number").slice(0, 1);
    return picked.map((c) => c.key);
}
