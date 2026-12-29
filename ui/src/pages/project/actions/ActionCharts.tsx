/**
 * The Actions dashboard (ADR 0036): the checklist counted. Which open actions
 * matter most, where the cards cluster by type, and what became of the ones
 * already done.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import type { ActionCard } from "@/api/endpoints";
import { num, pct } from "@/app/format";
import { ACTION_TYPE_LABEL, actionTitle } from "@/lib/actionTypes";
import { ChartCard, Donut, ROLE, RankedBars, STATUS, Treemap, engineShort } from "@/components/viz";
import {
    actionStates,
    actionsByType,
    topOpenActions,
    type ActionState,
    type TypeCount,
} from "@/lib/activityCharts";

const STATE: Record<ActionState, { label: string; color: string }> = {
    open: { label: "Open", color: ROLE.client },
    pending: { label: "Done, awaiting the next window", color: ROLE.other },
    improved: { label: "Done, improved", color: STATUS.good },
    unchanged: { label: "Done, no change", color: STATUS.warning },
    regressed: { label: "Done, regressed", color: STATUS.critical },
};

const typeLabel = (type: string) => ACTION_TYPE_LABEL[type] ?? type;
const score = (v: number) => v.toFixed(1);
const clip = (text: string, max = 58) =>
    text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;

export function ActionCharts({
    actions,
    onOpen,
}: {
    actions: ActionCard[];
    /** Bring one action card into view. */
    onOpen: (id: string) => void;
}) {
    if (!actions.length) return null;
    return (
        <section aria-label="Dashboard" data-testid="action-charts">
            <Row gutter={[16, 16]}>
                <Col xs={24} xl={14}>
                    <TopActions actions={actions} onOpen={onOpen} />
                </Col>
                <Col xs={24} xl={10}>
                    <States actions={actions} />
                </Col>
                <Col span={24}>
                    <Types actions={actions} />
                </Col>
            </Row>
        </section>
    );
}

function TopActions({ actions, onOpen }: { actions: ActionCard[]; onOpen: (id: string) => void }) {
    const rows = useMemo(() => topOpenActions(actions), [actions]);
    const open = actions.filter((a) => a.status === "open").length;
    return (
        <ChartCard<ActionCard>
            title="Open actions with the largest impact"
            basis={
                rows.length
                    ? `The ${num(rows.length)} highest of ${num(open)} open actions. Impact is the card's own score; it ranks cards and is not a forecast.`
                    : undefined
            }
            label="Open actions ranked by impact score."
            empty="Every action is done."
            note="Select a bar to jump to its card."
            exportText={{ note: "" }}
            exportAs={{ shape: "bars", series: ["i"], colours: { i: ROLE.client } }}
            table={{
                rowKey: (a) => a.id,
                rows,
                columns: [
                    { title: "Action", key: "t", render: (a) => actionTitle(a) },
                    { title: "Type", key: "y", render: (a) => typeLabel(a.type) },
                    {
                        title: "Platform",
                        key: "e",
                        render: (a) => (a.engine ? engineShort(a.engine) : "—"),
                    },
                    {
                        title: "Impact",
                        key: "i",
                        align: "right",
                        render: (a) => score(a.impact_score),
                    },
                ],
            }}
        >
            <RankedBars
                wide
                format={score}
                onSelect={onOpen}
                rows={rows.map((a) => ({
                    key: a.id,
                    label: (
                        <span className="pe-viz-text" title={actionTitle(a)}>
                            {clip(actionTitle(a))}
                        </span>
                    ),
                    labelText: actionTitle(a),
                    value: a.impact_score,
                    color: ROLE.client,
                    detail: `${typeLabel(a.type)}${a.engine ? ` · ${engineShort(a.engine)}` : ""}`,
                }))}
            />
        </ChartCard>
    );
}

function States({ actions }: { actions: ActionCard[] }) {
    const rows = useMemo(() => actionStates(actions), [actions]);
    return (
        <ChartCard
            title="What became of the actions"
            basis={`${num(actions.length)} actions. A done action gets its outcome at the next consolidation.`}
            label="Actions split into open, done and awaiting an outcome, and done with each outcome."
            exportAs={{ shape: "donut", series: ["c"], rowColour: (r) => STATE[r.state].color }}
            table={{
                rowKey: (r) => r.state,
                rows,
                columns: [
                    { title: "State", key: "s", render: (r) => STATE[r.state].label },
                    { title: "Actions", key: "c", align: "right", render: (r) => num(r.count) },
                    {
                        title: "Share",
                        key: "p",
                        align: "right",
                        render: (r) => pct(r.count / actions.length),
                    },
                ],
            }}
        >
            <Donut
                unit="actions"
                slices={rows.map((r) => ({
                    key: r.state,
                    label: STATE[r.state].label,
                    value: r.count,
                    color: STATE[r.state].color,
                }))}
            />
        </ChartCard>
    );
}

function Types({ actions }: { actions: ActionCard[] }) {
    const rows = useMemo(() => actionsByType(actions), [actions]);
    return (
        <ChartCard<TypeCount>
            title="Where the actions cluster"
            basis="Tile area is the number of actions of a type; its shade is the share of them still open, on the scale below."
            label="Action types as tiles sized by the number of actions and shaded by the share still open."
            exportText={{ basis: "Every action by type, and how many of each are still open." }}
            exportAs={{ shape: "bars", series: ["n", "o"] }}
            table={{
                rowKey: (r) => r.type,
                rows,
                columns: [
                    { title: "Type", key: "t", render: (r) => typeLabel(r.type) },
                    { title: "Actions", key: "n", align: "right", render: (r) => num(r.total) },
                    { title: "Open", key: "o", align: "right", render: (r) => num(r.open) },
                    {
                        title: "Share open",
                        key: "s",
                        align: "right",
                        render: (r) => pct(r.open / r.total),
                    },
                ],
            }}
        >
            <Treemap
                height={170}
                scale={["none open", "all open"]}
                items={rows.map((r) => ({
                    key: r.type,
                    label: typeLabel(r.type),
                    value: r.total,
                    t: r.open / r.total,
                    text: `${num(r.open)} of ${num(r.total)} open`,
                    title: `${typeLabel(r.type)}: ${num(r.total)} actions, ${num(r.open)} still open`,
                }))}
            />
        </ChartCard>
    );
}
