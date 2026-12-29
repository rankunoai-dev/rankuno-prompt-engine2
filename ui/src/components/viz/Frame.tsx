/**
 * The frame every chart sits in (ADR 0036): a title, the basis of the numbers,
 * the chart, and a table view holding the same values, so nothing is reachable
 * only by hover. Charts here are plain HTML and SVG, so they render in tests.
 */
import { useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Button, Card, Space, Table } from "antd";
import { ExportButton } from "@/components/export";
import type { Cell, ColumnKind, ExportBlock } from "@/lib/exports/doc";
import { fromViz, textOf, type ChartExport } from "@/lib/exports/fromViz";
import "./viz.css";

export interface VizColumn<R> {
    title: string;
    key: string;
    align?: "left" | "right" | "center";
    render: (row: R) => ReactNode;
    /**
     * The raw value for a download, where the words on screen lose something: a
     * date printed without its year, a price printed at a fixed precision.
     */
    value?: (row: R) => Cell | undefined;
    kind?: ColumnKind;
    decimals?: number;
}

export interface VizTable<R> {
    columns: VizColumn<R>[];
    rows: R[];
    rowKey: (row: R) => string;
}

interface ChartCardProps<R> {
    title: ReactNode;
    /** What the numbers count and over what: "300 answers · 1 run". */
    basis?: ReactNode;
    /** One sentence for a screen reader: what the chart shows. */
    label: string;
    table: VizTable<R>;
    /** A caveat that must travel with the chart; hidden with it when empty. */
    note?: ReactNode;
    extra?: ReactNode;
    /** The sentence shown in place of the chart when the table has no rows. */
    empty?: ReactNode;
    /** How a downloaded file draws this; `none` sends the table alone. */
    exportAs?: ChartExport<R> | "none";
    /** Words for the file where the ones here describe the drawing or a click. */
    exportText?: { basis?: string; note?: string };
    /** More blocks for the file: the other half of a toggle on this card. */
    exportMore?: () => ExportBlock[];
    children: ReactNode;
}

export function ChartCard<R>({
    title,
    basis,
    label,
    table,
    note,
    extra,
    empty,
    exportAs,
    exportText,
    exportMore,
    children,
}: ChartCardProps<R>) {
    const [showTable, setShowTable] = useState(false);
    const hasData = table.rows.length > 0;
    const name = textOf(title) || label;
    const download = (
        <ExportButton
            title={name}
            blocks={() => [
                fromViz(name, table, {
                    basis: exportText?.basis ?? textOf(basis),
                    note: exportText?.note ?? textOf(note),
                    empty: textOf(empty),
                    draw: exportAs,
                }),
                ...(exportMore?.() ?? []),
            ]}
        />
    );
    return (
        <Card
            title={title}
            size="small"
            extra={
                extra ? (
                    <Space size={4}>
                        {extra}
                        {download}
                    </Space>
                ) : (
                    download
                )
            }
            className="pe-viz-card"
        >
            <div className="pe-viz">
                {basis && <div className="pe-viz-basis">{basis}</div>}
                {!hasData ? (
                    <div className="pe-viz-empty">{empty ?? "Nothing to draw yet."}</div>
                ) : showTable ? (
                    <Table
                        size="small"
                        pagination={
                            table.rows.length > 12 ? { pageSize: 12, size: "small" } : false
                        }
                        rowKey={table.rowKey}
                        dataSource={table.rows}
                        columns={table.columns.map((c) => ({
                            title: c.title,
                            key: c.key,
                            align: c.align,
                            render: (_: unknown, row: R) => c.render(row),
                        }))}
                    />
                ) : (
                    // A group, not an image: the marks inside carry their own labels
                    // and take keyboard focus, which an image's children may not.
                    <div role="group" aria-label={label}>
                        {children}
                    </div>
                )}
                {hasData && note && <div className="pe-viz-note">{note}</div>}
                {hasData && (
                    <div className="pe-viz-foot">
                        <Button
                            size="small"
                            type="link"
                            style={{ paddingInline: 0, height: "auto" }}
                            onClick={() => setShowTable((v) => !v)}
                        >
                            {showTable ? "Chart view" : "Table view"}
                        </Button>
                    </div>
                )}
            </div>
        </Card>
    );
}

export interface LegendItem {
    key: string;
    label: ReactNode;
    color: string;
    /** `light` is the paler twin of a solid series; `line` and `dash` are reference marks. */
    shape?: "square" | "light" | "line" | "dash" | "ring";
}

export function Legend({ items }: { items: LegendItem[] }) {
    if (!items.length) return null;
    return (
        <div className="pe-viz-legend">
            {items.map((it) => (
                <span key={it.key}>
                    {it.shape === "line" || it.shape === "dash" ? (
                        <i
                            className={`pe-viz-swatch-line${it.shape === "dash" ? " pe-viz-swatch-dash" : ""}`}
                            style={{ color: it.color }}
                        />
                    ) : (
                        <i
                            className="pe-viz-swatch"
                            style={
                                it.shape === "ring"
                                    ? { border: `1.5px solid ${it.color}`, boxSizing: "border-box" }
                                    : {
                                          background: it.color,
                                          opacity: it.shape === "light" ? 0.4 : 1,
                                      }
                            }
                        />
                    )}
                    {it.label}
                </span>
            ))}
        </div>
    );
}

/** The element's width, so an SVG chart can lay out in real pixels. */
export function useWidth<T extends HTMLElement>(fallback = 560): [RefObject<T>, number] {
    const ref = useRef<T>(null);
    const [width, setWidth] = useState(fallback);
    useLayoutEffect(() => {
        const el = ref.current;
        if (!el) return;
        const measure = () => {
            const w = el.clientWidth;
            if (w > 0) setWidth(w);
        };
        measure();
        if (typeof ResizeObserver === "undefined") return;
        const observer = new ResizeObserver(measure);
        observer.observe(el);
        return () => observer.disconnect();
    }, []);
    return [ref, width];
}

/** Round axis ticks from 0 to at least `max`. */
export function niceTicks(max: number, count = 4): number[] {
    if (!(max > 0)) return [0, 1];
    const raw = max / count;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? raw;
    const ticks: number[] = [];
    for (let v = 0; v < max + step * 0.999; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
    return ticks;
}
