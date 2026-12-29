/**
 * The Atlas charts (ADR 0036), built from the chart kit over the same index,
 * filters and as-of run as every other Atlas view. The three older Atlas
 * charts stay as they are; these answer what a table of rates cannot show at
 * a glance: where the platforms agree, and who the citations go to.
 */
import { useMemo } from "react";
import { Col, Row } from "antd";
import { num, pct } from "@/app/format";
import {
    ChartCard,
    Flow,
    HeatGrid,
    Legend,
    OverlapChart,
    ROLE,
    Treemap,
    countOverlap,
    engineColor,
    engineName,
    engineShort,
    overlapRows,
    type OverlapRow,
    type VizColumn,
} from "@/components/viz";
import { contentGaps, shareOfVoice, type DomainShare, type GapGroup } from "@/lib/atlas";
import {
    CITE_ROLES,
    citedMembership,
    domainOnEngine,
    peakShare,
    roleFlow,
    topCitedDomains,
    type CiteRole,
} from "@/lib/atlasCharts";
import { useAtlasState } from "./AtlasContext";

const DOMAINS_DRAWN = 10;

const ROLE_NAME: Record<CiteRole, string> = {
    client: "You",
    comp: "Named rivals",
    other: "Other sites",
};
const ROLE_FILL: Record<CiteRole, string> = {
    client: ROLE.client,
    comp: ROLE.competitor,
    other: ROLE.other,
};
const ROLE_TAG: Record<CiteRole, string> = { client: "you", comp: "rival", other: "" };

export function AtlasCharts() {
    return (
        <section aria-label="Dashboard" data-testid="atlas-charts">
            <Row gutter={[12, 12]}>
                <Col xs={24} xl={10}>
                    <CitedOverlap />
                </Col>
                <Col xs={24} xl={14}>
                    <CitationFlow />
                </Col>
                <Col span={24}>
                    <DomainGrid />
                </Col>
            </Row>
        </section>
    );
}

function CitedOverlap() {
    const { index, prompts, engines, asOf } = useAtlasState();
    const membership = useMemo(
        () => citedMembership(index, prompts, engines, asOf),
        [index, prompts, engines, asOf],
    );
    const overlap = useMemo(
        () => countOverlap(membership.memberships, engines),
        [membership, engines],
    );
    const sets = engines.map((e) => ({ key: e, label: engineShort(e), color: engineColor(e) }));
    const rows = overlapRows(sets, overlap, "No platform cites you");
    const drawn = overlap.total > 0 && engines.length >= 2;
    return (
        <ChartCard<OverlapRow>
            title="Which platforms cite you"
            basis={
                drawn
                    ? `${num(overlap.total)} prompts with an answer, latest answer per platform. ${num(overlap.none)} cited on no platform.`
                    : undefined
            }
            label="Prompts in view grouped by the exact set of platforms whose latest answer cites the brand."
            empty={
                engines.length < 2
                    ? "Overlap needs at least two platforms switched on."
                    : "No prompt in view has an answer yet."
            }
            note={[
                membership.unanswered > 0 &&
                    `${num(membership.unanswered)} prompt${membership.unanswered === 1 ? " has" : "s have"} no answer on these platforms and ${membership.unanswered === 1 ? "is" : "are"} left out.`,
                sets.length <= 3 && "Circle sizes are not to scale; read the numbers.",
            ]
                .filter(Boolean)
                .join(" ")}
            exportAs={{ shape: "bars", series: ["c"] }}
            exportText={{
                note: membership.unanswered
                    ? `${num(membership.unanswered)} prompts have no answer on these platforms and are left out.`
                    : "",
            }}
            table={{
                rowKey: (r) => r.key,
                rows: drawn ? rows : [],
                columns: [
                    { title: "Platforms", key: "l", render: (r) => r.label },
                    { title: "Prompts", key: "c", align: "right", render: (r) => num(r.count) },
                    { title: "Share", key: "s", align: "right", render: (r) => pct(r.share) },
                ],
            }}
        >
            {sets.length > 3 && (
                <Legend items={sets.map((s) => ({ key: s.key, label: s.label, color: s.color }))} />
            )}
            <OverlapChart sets={sets} overlap={overlap} unit="prompts" />
        </ChartCard>
    );
}

interface FlowRow {
    engine: string;
    total: number;
    byRole: Record<CiteRole, number>;
}

function CitationFlow() {
    const { index, prompts, engines, asOf } = useAtlasState();
    const sov = useMemo(
        () => shareOfVoice(index, prompts, engines, asOf),
        [index, prompts, engines, asOf],
    );
    const links = useMemo(() => roleFlow(sov.domains, engines), [sov, engines]);
    const rows: FlowRow[] = engines
        .map((engine) => {
            const byRole = { client: 0, comp: 0, other: 0 } as Record<CiteRole, number>;
            for (const l of links) if (l.engine === engine) byRole[l.role] = l.value;
            return { engine, byRole, total: byRole.client + byRole.comp + byRole.other };
        })
        .filter((r) => r.total > 0);
    const total = rows.reduce((sum, r) => sum + r.total, 0);
    const mine = rows.reduce((sum, r) => sum + r.byRole.client, 0);
    const share = (r: FlowRow, role: CiteRole) => pct(r.total ? r.byRole[role] / r.total : null);
    return (
        <ChartCard<FlowRow>
            title="Who each platform's citations go to"
            basis={
                total
                    ? `${num(total)} citations in ${num(sov.total)} answers; one citation is one answer citing one site. ${pct(mine / total)} go to you.`
                    : undefined
            }
            label="Citations per platform, split between the brand's own sites, named rivals and every other site."
            empty="No answer in view cites a site yet."
            note="Rivals are the competitor domains set on the project; a rival not listed there counts under other sites."
            exportAs={{ shape: "stacked", series: [...CITE_ROLES], colours: ROLE_FILL }}
            table={{
                rowKey: (r) => r.engine,
                rows,
                columns: [
                    { title: "Platform", key: "p", render: (r) => engineName(r.engine) },
                    { title: "Citations", key: "t", align: "right", render: (r) => num(r.total) },
                    ...CITE_ROLES.map((role): VizColumn<FlowRow> => ({
                        title: ROLE_NAME[role],
                        key: role,
                        align: "right",
                        render: (r) => `${num(r.byRole[role])} (${share(r, role)})`,
                    })),
                ],
            }}
        >
            <Flow
                unit="citations"
                height={Math.max(220, rows.length * 44)}
                left={rows.map((r) => ({
                    key: r.engine,
                    label: engineShort(r.engine),
                    color: engineColor(r.engine),
                }))}
                right={CITE_ROLES.filter((role) => links.some((l) => l.role === role)).map(
                    (role) => ({ key: role, label: ROLE_NAME[role], color: ROLE_FILL[role] }),
                )}
                links={links.map((l) => ({ from: l.engine, to: l.role, value: l.value }))}
                describe={(from, to, value) => {
                    const row = rows.find((r) => r.engine === from.key);
                    return `${engineName(from.key)} to ${to.label.toLowerCase()}: ${num(value)} citations, ${pct(row?.total ? value / row.total : null)} of its ${num(row?.total ?? 0)}`;
                }}
            />
        </ChartCard>
    );
}

function DomainGrid() {
    const { index, prompts, engines, asOf, filters, setFilters, goView } = useAtlasState();
    const sov = useMemo(
        () => shareOfVoice(index, prompts, engines, asOf),
        [index, prompts, engines, asOf],
    );
    const cited = sov.domains.filter((d) => d.count > 0).length;
    const rows = useMemo(() => topCitedDomains(sov.domains, DOMAINS_DRAWN), [sov]);
    const peak = peakShare(rows, engines, sov.perEngineTotal);
    const drawn = sov.total > 0 && peak > 0;
    const name = (d: DomainShare) =>
        ROLE_TAG[d.role] ? `${d.domain} (${ROLE_TAG[d.role]})` : d.domain;
    return (
        <ChartCard<DomainShare>
            title="Which sites each platform cites"
            basis={
                drawn
                    ? `Your sites, then the ${num(Math.max(0, rows.length - rows.filter((d) => d.role === "client").length))} most cited of ${num(cited)} sites. Each cell: the share of that platform's answers citing the site.`
                    : undefined
            }
            label="Sites against platforms; each cell is the share of the platform's answers in view that cite the site."
            empty="No answer in view cites a site yet."
            note="Select a cell to see every prompt where that site is cited."
            exportAs={{
                shape: "bars",
                colours: Object.fromEntries(engines.map((e) => [e, engineColor(e)])),
            }}
            exportText={{ note: "" }}
            table={{
                rowKey: (d) => d.domain,
                rows: drawn ? rows : [],
                columns: [
                    { title: "Site", key: "d", render: (d) => name(d) },
                    ...engines.map((e): VizColumn<DomainShare> => ({
                        title: engineShort(e),
                        key: e,
                        align: "right",
                        render: (d) => {
                            const c = domainOnEngine(d, e, sov.perEngineTotal);
                            return c.share === null
                                ? "—"
                                : `${pct(c.share)} (${num(c.cited)} of ${num(c.answers)})`;
                        },
                    })),
                ],
            }}
        >
            <HeatGrid
                corner="Site \ platform"
                scale={["0% of answers", `${pct(peak)} of answers`]}
                rows={rows.map((d) => ({ key: d.domain, label: name(d), domain: d }))}
                cols={engines.map((e) => ({ key: e as string, label: engineShort(e) }))}
                onCell={(r) => {
                    setFilters({ ...filters, domain: r.key });
                    goView("voice");
                }}
                cell={(r, c) => {
                    const on = domainOnEngine(r.domain, c.key, sov.perEngineTotal);
                    const where = `${r.key} on ${engineName(c.key)}`;
                    if (on.share === null)
                        return { t: null, text: "—", title: `${where}: no answer in view` };
                    return {
                        t: peak > 0 ? on.share / peak : 0,
                        text: pct(on.share),
                        title: `${where}: cited in ${num(on.cited)} of ${num(on.answers)} answers (${pct(on.share)})`,
                    };
                }}
            />
        </ChartCard>
    );
}

/** The content gaps as tiles: how many prompts each missing page would serve. */
export function GapMap() {
    const { index, prompts, engines, asOf } = useAtlasState();
    const gaps = useMemo(
        () => contentGaps(index, prompts, engines, asOf),
        [index, prompts, engines, asOf],
    );
    const peak = Math.max(0, ...gaps.map((g) => g.alreadyCited / g.prompts.length));
    const line = (g: GapGroup) =>
        [
            `${num(g.prompts.length)} prompt${g.prompts.length === 1 ? "" : "s"}`,
            g.volume > 0 && `${num(g.volume)} searches a month`,
            `${num(g.alreadyCited)} already cited without a page`,
        ]
            .filter(Boolean)
            .join(" · ");
    return (
        <ChartCard<GapGroup>
            title="Pages to create, by the prompts they would serve"
            basis="Tile area is the number of prompts with no page mapped to them; its shade is the share already cited without one, on the scale below."
            label="Missing pages as tiles sized by the prompts they would serve and shaded by the share of those prompts already cited."
            empty="No content gap in the current selection."
            exportAs={{ shape: "bars", series: ["p"] }}
            exportText={{
                basis: "Topics with no page mapped to their prompts, and how many of those prompts already earn a citation without one.",
            }}
            table={{
                rowKey: (g) => g.subtopic,
                rows: gaps,
                columns: [
                    { title: "Page needed", key: "s", render: (g) => g.subtopic },
                    {
                        title: "Prompts",
                        key: "p",
                        align: "right",
                        render: (g) => num(g.prompts.length),
                    },
                    {
                        title: "Searches a month",
                        key: "v",
                        align: "right",
                        render: (g) => (g.volume > 0 ? num(g.volume) : "—"),
                    },
                    {
                        title: "Already cited",
                        key: "c",
                        align: "right",
                        render: (g) =>
                            `${num(g.alreadyCited)} (${pct(g.alreadyCited / g.prompts.length)})`,
                    },
                ],
            }}
        >
            <Treemap
                height={gaps.length > 8 ? 260 : 200}
                scale={["0% already cited", `${pct(peak)} already cited`]}
                items={gaps.map((g) => ({
                    key: g.subtopic,
                    label: g.subtopic,
                    value: g.prompts.length,
                    t: peak > 0 ? g.alreadyCited / g.prompts.length / peak : 0,
                    text: `${num(g.prompts.length)} prompt${g.prompts.length === 1 ? "" : "s"}`,
                    title: `${g.subtopic}: ${line(g)}`,
                }))}
            />
        </ChartCard>
    );
}
