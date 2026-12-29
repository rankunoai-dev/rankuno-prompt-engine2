/**
 * The Costs dashboard (ADR 0036): the cost report, drawn. Money is the
 * ledger's "actual" figure throughout (vendor-reported, else modelled, else the
 * estimate), the same one the tiles and the tables print.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import type { CostRecommendation, CostReport, VendorCost } from "@/api/endpoints";
import { fmtDate, money, num, pct } from "@/app/format";
import {
    BulletBars,
    ChartCard,
    Donut,
    Legend,
    ROLE,
    STATUS,
    StackedBars,
    TimeColumns,
    seriesColor,
} from "@/components/viz";
import {
    OTHER_VENDORS,
    VENDOR_ORDER,
    callOutcomes,
    dailySpend,
    namedVendors,
    vendorShares,
    type SpendDay,
    type VendorShare,
} from "@/lib/costCharts";

const money4 = (v: number) => money(v, 4);
/** A per-unit price can be a fraction of a cent; four digits would print $0.0000. */
const rate = (v: number) => money(v, v > 0 && v < 0.001 ? 7 : 4);

const vendorLabel = (key: string) => (key === OTHER_VENDORS ? "Other vendors" : key);
const vendorColor = (key: string) => {
    const slot = VENDOR_ORDER.indexOf(key);
    return key === OTHER_VENDORS || slot < 0 ? ROLE.other : seriesColor(slot);
};

export function CostCharts({ report }: { report: CostReport }) {
    const named = useMemo(() => namedVendors(report.vendors), [report.vendors]);
    return (
        <section aria-label="Dashboard" data-testid="cost-charts">
            <Row gutter={[12, 12]}>
                <Col xs={24} xl={9}>
                    <VendorShareChart report={report} />
                </Col>
                <Col xs={24} xl={15}>
                    <DailySpendChart report={report} named={named} />
                </Col>
                <Col xs={24} xl={12}>
                    <Outcomes vendors={report.vendors} />
                </Col>
                <Col xs={24} xl={12}>
                    <Rates rows={report.recommendations} />
                </Col>
            </Row>
        </section>
    );
}

function VendorShareChart({ report }: { report: CostReport }) {
    const rows = useMemo(() => vendorShares(report.vendors), [report.vendors]);
    const total = rows.reduce((sum, r) => sum + r.actual, 0);
    return (
        <ChartCard<VendorShare>
            title="Spend by vendor"
            basis={`${money4(report.total_actual_usd)} actual spend over ${num(report.calls)} calls.`}
            label="Actual spend split by vendor."
            empty="No call in this scope has cost anything yet."
            exportAs={{ shape: "donut", series: ["a"], rowColour: (r) => vendorColor(r.key) }}
            table={{
                rowKey: (r) => r.key,
                rows: total > 0 ? rows : [],
                columns: [
                    { title: "Vendor", key: "v", render: (r) => vendorLabel(r.key) },
                    { title: "Actual", key: "a", align: "right", render: (r) => money4(r.actual) },
                    {
                        title: "Share",
                        key: "s",
                        align: "right",
                        render: (r) => pct(total ? r.actual / total : null),
                    },
                    { title: "Calls", key: "c", align: "right", render: (r) => num(r.calls) },
                ],
            }}
        >
            <Donut
                unit="actual spend"
                format={money4}
                centre={{ value: money(total, 2), label: "actual" }}
                slices={rows.map((r) => ({
                    key: r.key,
                    label: vendorLabel(r.key),
                    value: r.actual,
                    color: vendorColor(r.key),
                }))}
            />
        </ChartCard>
    );
}

function DailySpendChart({ report, named }: { report: CostReport; named: string[] }) {
    const days = useMemo(() => dailySpend(report.daily, named), [report.daily, named]);
    const keys = [...named, ...(days.some((d) => d.values[OTHER_VENDORS]) ? [OTHER_VENDORS] : [])];
    const series = keys.map((key) => ({
        key,
        label: vendorLabel(key),
        color: vendorColor(key),
    }));
    return (
        <ChartCard<SpendDay>
            title="Spend per day"
            basis={
                days.length
                    ? `Actual spend by UTC day, ${fmtDate(days[0]!.day)} to ${fmtDate(days[days.length - 1]!.day)}. A day with no call cost nothing and is drawn empty.`
                    : undefined
            }
            label="Actual spend per day, stacked by vendor."
            empty="No call in this scope has a day to show yet."
            exportText={{ basis: "Actual spend by UTC day. A day with no call cost nothing." }}
            exportAs={{
                shape: "stacked",
                series: keys,
                colours: Object.fromEntries(series.map((s) => [s.key, s.color])),
                limit: 60,
            }}
            table={{
                rowKey: (d) => d.day,
                rows: days,
                columns: [
                    {
                        title: "Day",
                        key: "d",
                        render: (d) => fmtDate(d.day),
                        value: (d) => d.day,
                        kind: "date",
                    },
                    { title: "Calls", key: "c", align: "right", render: (d) => num(d.calls) },
                    { title: "Failed", key: "f", align: "right", render: (d) => num(d.failed) },
                    { title: "Actual", key: "a", align: "right", render: (d) => money4(d.actual) },
                    ...series.map((s) => ({
                        title: s.label,
                        key: s.key,
                        align: "right" as const,
                        render: (d: SpendDay) => money4(d.values[s.key] ?? 0),
                    })),
                ],
            }}
        >
            <Legend items={series} />
            <TimeColumns
                unit="actual"
                format={(v) => money(v, v > 0 && v < 1 ? 2 : 0)}
                height={210}
                series={series}
                points={days.map((d) => ({
                    key: d.day,
                    label: fmtDate(d.day),
                    values: d.values,
                }))}
            />
        </ChartCard>
    );
}

const OUTCOME = [
    { key: "ok", label: "Answered", color: ROLE.other },
    { key: "errors", label: "Error", color: STATUS.critical },
    { key: "refused", label: "Refused before sending", color: STATUS.warning },
];

function Outcomes({ vendors }: { vendors: VendorCost[] }) {
    const rows = useMemo(() => callOutcomes(vendors), [vendors]);
    const failed = rows.reduce((sum, v) => sum + v.errors + v.refused, 0);
    const calls = rows.reduce((sum, v) => sum + v.calls, 0);
    return (
        <ChartCard<VendorCost>
            title="What became of the calls"
            basis={`${num(failed)} of ${num(calls)} calls failed. A refused call was stopped here, by a breaker or a spend cap, and cost nothing.`}
            label="For each vendor, the share of calls that were answered, that errored, and that were refused before sending."
            exportAs={{
                shape: "stacked",
                series: ["o", "e", "r"],
                colours: { o: ROLE.other, e: STATUS.critical, r: STATUS.warning },
            }}
            table={{
                rowKey: (v) => v.vendor,
                rows,
                columns: [
                    { title: "Vendor", key: "v", render: (v) => v.vendor },
                    { title: "Calls", key: "c", align: "right", render: (v) => num(v.calls) },
                    { title: "Answered", key: "o", align: "right", render: (v) => num(v.ok) },
                    { title: "Errors", key: "e", align: "right", render: (v) => num(v.errors) },
                    { title: "Refused", key: "r", align: "right", render: (v) => num(v.refused) },
                    {
                        title: "Failed",
                        key: "f",
                        align: "right",
                        render: (v) => pct(v.calls ? (v.errors + v.refused) / v.calls : null),
                    },
                ],
            }}
        >
            <Legend items={OUTCOME} />
            <StackedBars
                unit="calls"
                series={OUTCOME}
                rows={rows.map((v) => ({
                    key: v.vendor,
                    label: <span className="pe-viz-text">{v.vendor}</span>,
                    labelText: v.vendor,
                    values: { ok: v.ok, errors: v.errors, refused: v.refused },
                }))}
            />
        </ChartCard>
    );
}

function Rates({ rows }: { rows: CostRecommendation[] }) {
    return (
        <ChartCard<CostRecommendation>
            title="Configured price against the price paid"
            basis="Per vendor: the mean price observed, the price the ledger reserves today, and the price suggested."
            label="For each cost setting, the observed mean price as a bar, the configured price as a solid tick and the suggested price as a dashed tick."
            empty="No vendor has an answered call to measure a price from."
            note="Each row has its own scale: a per-call price and a per-unit price cannot share one."
            exportAs="none"
            exportText={{
                note: "Each row has its own unit; the prices are not comparable down the column.",
            }}
            table={{
                rowKey: (r) => r.setting,
                rows,
                columns: [
                    { title: "Vendor", key: "v", render: (r) => r.vendor },
                    { title: "Unit", key: "u", render: (r) => r.unit },
                    {
                        title: "Observed",
                        key: "o",
                        align: "right",
                        render: (r) => rate(r.observed_mean),
                        value: (r) => r.observed_mean,
                        kind: "usd",
                        decimals: 7,
                    },
                    {
                        title: "Configured",
                        key: "c",
                        align: "right",
                        render: (r) => rate(r.current),
                        value: (r) => r.current,
                        kind: "usd",
                        decimals: 7,
                    },
                    {
                        title: "Suggested",
                        key: "s",
                        align: "right",
                        render: (r) => rate(r.suggested),
                        value: (r) => r.suggested,
                        kind: "usd",
                        decimals: 7,
                    },
                ],
            }}
        >
            <Legend
                items={[
                    { key: "m", label: "Observed mean", color: seriesColor(0) },
                    { key: "c", label: "Configured today", color: "var(--viz-ink)", shape: "line" },
                    { key: "s", label: "Suggested", color: "var(--viz-ink-2)", shape: "dash" },
                ]}
            />
            <BulletBars
                format={rate}
                rows={rows.map((r) => ({
                    key: r.setting,
                    label: <span className="pe-viz-text">{`${r.vendor} · ${r.unit}`}</span>,
                    labelText: `${r.vendor}, ${r.unit}`,
                    measured: r.observed_mean,
                    current: r.current,
                    target: r.suggested,
                }))}
            />
        </ChartCard>
    );
}
