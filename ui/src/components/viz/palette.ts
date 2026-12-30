/**
 * Colour roles for every chart in the app (ADR 0036). A chart never picks a
 * hex of its own: a platform takes its fixed colour, a brand takes its role,
 * a state takes a status token, a magnitude takes the one-hue ramp.
 *
 * The CSS variables are declared in `viz.css` with a light and a dark value.
 * Platform colours are plain hex because they are the same in both modes.
 */
import { ENGINE_COLOR, ENGINE_LABEL, ENGINE_SHORT } from "@/app/theme";

/**
 * Display order for platforms in a chart. It follows the hue order the palette
 * validator passes (blue, orange, green, yellow, pink, violet), so neighbours
 * are as far apart as six fixed hues allow. Not every pair clears the
 * colour-blind floor, which is why every chart also names the platform in a
 * label and keeps a table view.
 */
export const ENGINE_ORDER: readonly string[] = [
    "GOOGLE_AI_OVERVIEW",
    "CHATGPT_SEARCH",
    "PERPLEXITY",
    "COPILOT",
    "GOOGLE_AI_MODE",
    "GEMINI",
];

export function orderEngines<T extends string>(engines: readonly T[]): T[] {
    const rank = (e: string) => {
        const i = ENGINE_ORDER.indexOf(e);
        return i < 0 ? ENGINE_ORDER.length : i;
    };
    return [...engines].sort((a, b) => rank(a) - rank(b) || a.localeCompare(b));
}

export const engineColor = (engine: string): string => ENGINE_COLOR[engine] ?? "var(--viz-other)";
export const engineName = (engine: string): string => ENGINE_LABEL[engine] ?? engine;
export const engineShort = (engine: string): string => ENGINE_SHORT[engine] ?? engine;

/** Categorical slots, in the validated order. Assign in order; never cycle past eight. */
export const SERIES: readonly string[] = [
    "var(--viz-s1)",
    "var(--viz-s2)",
    "var(--viz-s3)",
    "var(--viz-s4)",
    "var(--viz-s5)",
    "var(--viz-s6)",
    "var(--viz-s7)",
    "var(--viz-s8)",
];

/** The colour of slot `i`, or the "other" grey once the eight slots are used. */
export const seriesColor = (i: number): string => SERIES[i] ?? "var(--viz-other)";

/** Whose domain or brand a mark stands for. */
export const ROLE = {
    client: "var(--viz-client)",
    competitor: "var(--viz-competitor)",
    other: "var(--viz-other)",
} as const;

/** States. Reserved: never used to tell two ordinary series apart. */
export const STATUS = {
    good: "var(--ant-color-success)",
    warning: "var(--ant-color-warning)",
    critical: "var(--ant-color-error)",
    neutral: "var(--viz-other)",
    none: "var(--viz-track)",
} as const;

const RAMP = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"];

function hexToRgb(hex: string): [number, number, number] {
    const n = parseInt(hex.slice(1), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/**
 * One-hue ramp for a magnitude between 0 and 1. On the light surface more is
 * darker; on the dark surface more is lighter, so "near zero" recedes toward
 * the surface in both modes.
 */
export function seqColor(t: number, dark: boolean): string {
    const clamped = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0));
    const ramp = dark ? [...RAMP].reverse() : RAMP;
    const pos = clamped * (ramp.length - 1);
    const i = Math.min(ramp.length - 2, Math.floor(pos));
    const f = pos - i;
    const a = hexToRgb(ramp[i]!);
    const b = hexToRgb(ramp[i + 1]!);
    const mix = a.map((v, k) => Math.round(v + (b[k]! - v) * f));
    return `rgb(${mix[0]}, ${mix[1]}, ${mix[2]})`;
}

/** White or near-black ink for a label printed inside a fill. */
export function inkOn(fill: string): string {
    const m = fill.match(/rgb\((\d+),\s*(\d+),\s*(\d+)\)/);
    const [r, g, b] = m
        ? [Number(m[1]), Number(m[2]), Number(m[3])]
        : fill.startsWith("#")
          ? hexToRgb(fill)
          : [0, 0, 0];
    const lin = (v: number) => {
        const s = v / 255;
        return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    };
    const luminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
    // Whichever ink has the higher contrast: the two are equal at about 0.18.
    return luminance > 0.18 ? "#0b0b0b" : "#ffffff";
}

/** A rough text width in pixels, enough to decide whether a label fits its mark. */
export const textWidth = (text: string, size = 11): number => text.length * size * 0.58;
