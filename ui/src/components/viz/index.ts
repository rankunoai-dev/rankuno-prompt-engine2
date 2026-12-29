/** The chart kit (ADR 0036). Import charts from here, never from a chart library. */
export { ChartCard, Legend, useWidth, niceTicks } from "./Frame";
export type { LegendItem, VizColumn, VizTable } from "./Frame";
export {
    BulletBars,
    DivergingBars,
    Funnel,
    MiniBars,
    RangePlot,
    RankedBars,
    RateBars,
    SegBar,
    StackedBars,
} from "./bars";
export type {
    BulletRow,
    DivergeRow,
    FunnelStage,
    RangeRow,
    RankedRow,
    RateBar,
    RateRow,
    Segment,
    StackRow,
    StackSeries,
} from "./bars";
export { Donut } from "./Donut";
export type { DonutSlice } from "./Donut";
export { HeatGrid } from "./HeatGrid";
export type { HeatCell } from "./HeatGrid";
export { ComboBars, OverlapChart, Venn, overlapRows } from "./Venn";
export type { OverlapRow, VennSet } from "./Venn";
export { comboKey, comboLabel, countOverlap } from "./sets";
export type { Combo, Overlap } from "./sets";
export { LineChart, Spark, TimeColumns } from "./time";
export type { ColumnPoint, LineMarker, LineSeries } from "./time";
export { Bubble, Flow, Treemap, Waterfall } from "./shapes";
export type { BubblePoint, FlowNode, TreeItem, WaterfallStep } from "./shapes";
export type { FlowLink } from "./layout";
export {
    ENGINE_ORDER,
    ROLE,
    SERIES,
    STATUS,
    engineColor,
    engineName,
    engineShort,
    orderEngines,
    seriesColor,
} from "./palette";
