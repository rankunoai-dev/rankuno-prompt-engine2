/**
 * A grid of magnitudes: rows against columns, one hue, more is stronger. Every
 * cell prints its value, so colour is never the only way to read it.
 */
import { Tooltip } from "antd";
import { useIsDark } from "@/app/ThemeProvider";
import { inkOn, seqColor } from "./palette";

export interface HeatCell {
    /** Position on the scale, 0 to 1. Null when there is nothing to measure. */
    t: number | null;
    /** What the cell prints. */
    text: string;
    /** The full sentence for hover and screen readers. */
    title: string;
}

export function HeatGrid<
    R extends { key: string; label: string },
    C extends { key: string; label: string },
>({
    rows,
    cols,
    cell,
    corner,
    scale,
    onCell,
    labelWidth,
    wrapHeads = false,
}: {
    rows: R[];
    cols: C[];
    cell: (row: R, col: C) => HeatCell;
    corner?: string;
    /** Labels for the two ends of the scale: ["0%", "100%"]. */
    scale: [string, string];
    onCell?: (row: R, col: C) => void;
    /**
     * Width of the row-label column. The grid's columns are otherwise equal, so
     * with many columns a long row label is cut; give it room here.
     */
    labelWidth?: number | string;
    /** Let a long column heading take a second line instead of being cut. */
    wrapHeads?: boolean;
}) {
    const dark = useIsDark();
    return (
        <div>
            <table className={wrapHeads ? "pe-viz-grid pe-viz-grid-wrap" : "pe-viz-grid"}>
                <thead>
                    <tr>
                        <th scope="col" style={{ textAlign: "left", width: labelWidth }}>
                            {corner ?? ""}
                        </th>
                        {cols.map((c) => (
                            <th key={c.key} scope="col" title={c.label}>
                                {c.label}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {rows.map((r) => (
                        <tr key={r.key}>
                            <th scope="row" title={r.label}>
                                {r.label}
                            </th>
                            {cols.map((c) => {
                                const data = cell(r, c);
                                const fill =
                                    data.t === null ? "var(--viz-track)" : seqColor(data.t, dark);
                                const ink = data.t === null ? "var(--viz-ink-3)" : inkOn(fill);
                                return (
                                    <td key={c.key} style={{ background: fill, color: ink }}>
                                        <Tooltip title={data.title}>
                                            {onCell ? (
                                                <button
                                                    type="button"
                                                    aria-label={data.title}
                                                    onClick={() => onCell(r, c)}
                                                >
                                                    {data.text}
                                                </button>
                                            ) : (
                                                <span
                                                    tabIndex={0}
                                                    className="pe-viz-focus"
                                                    aria-label={data.title}
                                                    style={{
                                                        display: "grid",
                                                        placeItems: "center",
                                                        height: "100%",
                                                    }}
                                                >
                                                    {data.text}
                                                </span>
                                            )}
                                        </Tooltip>
                                    </td>
                                );
                            })}
                        </tr>
                    ))}
                </tbody>
            </table>
            <div className="pe-viz-scale" aria-hidden>
                {scale[0]}
                <i
                    style={{
                        background: `linear-gradient(90deg, ${seqColor(0, dark)}, ${seqColor(0.5, dark)}, ${seqColor(1, dark)})`,
                    }}
                />
                {scale[1]}
            </div>
        </div>
    );
}
