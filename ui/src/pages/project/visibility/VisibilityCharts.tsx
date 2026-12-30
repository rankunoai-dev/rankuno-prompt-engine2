/**
 * The Visibility dashboard (ADR 0036): the overview payload, drawn. Charts
 * follow the period and platform filters of the page, count answers, pairs or
 * prompts and say which, and never draw a figure nobody has looked up.
 */
import { useMemo, useState } from "react";
import { Col, Row, Segmented } from "antd";
import type {
    VisibilityBrand,
    VisibilityOverview,
    VisibilityPlatform,
    VisibilitySentiment,
    VisibilitySource,
    VisibilityTopic,
} from "@/api/endpoints";
import { num, pct, pctRange } from "@/app/format";
import { EngineDot } from "@/components/EngineTag";
import {
    Bubble,
    ChartCard,
    DivergingBars,
    Donut,
    HeatGrid,
    Legend,
    ROLE,
    RankedBars,
    RateBars,
    STATUS,
    Venn,
    engineColor,
    engineName,
    engineShort,
    orderEngines,
    overlapRows,
    seriesColor,
    type OverlapRow,
} from "@/components/viz";
import { rate } from "@/lib/exports/doc";
import {
    LINKED,
    NAMED,
    THIN_SENTIMENT,
    UNCLASSIFIED,
    citationGrid,
    citationRows,
    namedAndLinked,
    pairStates,
    plottableBrands,
    sentimentView,
    shareText,
    topSources,
    topicsOnce,
    type MixKind,
    type MixOwner,
    type MixRow,
    type PairState,
} from "@/lib/visibilityCharts";

const PAIR_COLOR: Record<PairState["key"], string> = {
    present: ROLE.client,
    rival: ROLE.competitor,
    open: ROLE.other,
};

const SOURCE_KIND: Record<string, { label: string; color: string }> = {
    client: { label: "Your site", color: ROLE.client },
    competitor: { label: "A rival's site", color: ROLE.competitor },
    search_engine: { label: "Search engine", color: ROLE.other },
    other: { label: "Third-party site", color: seriesColor(2) },
};

const BRAND_STATUS = {
    rival: { label: "Accepted rival", color: ROLE.competitor },
    pending: { label: "Not reviewed", color: seriesColor(6) },
} as const;

/** Beyond this many bubbles the chart is a smear of brands named once. */
const BRANDS_DRAWN = 25;

const brandStatus = (b: VisibilityBrand) =>
    b.status === "rival" ? BRAND_STATUS.rival : BRAND_STATUS.pending;

export function VisibilityCharts({ view }: { view: VisibilityOverview }) {
    const platforms = useMemo(() => {
        const rows = view.platforms ?? [];
        return orderEngines(rows.map((p) => p.engine)).map((e) =>
            rows.find((p) => p.engine === e)!,
        );
    }, [view.platforms]);
    return (
        <section aria-label="Dashboard" data-testid="visibility-charts">
            <Row gutter={[12, 12]}>
                <Col xs={24} xl={14}>
                    <PlatformRates platforms={platforms} />
                </Col>
                <Col xs={24} xl={10}>
                    <MentionShare view={view} platforms={platforms} />
                </Col>
                <Col xs={24} xl={10}>
                    <NamedOrLinked view={view} />
                </Col>
                <Col xs={24} xl={14}>
                    <PairStates view={view} />
                </Col>
                <Col span={24}>
                    <TopicRates view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <SourceBars view={view} />
                </Col>
                <Col xs={24} xl={12}>
                    <BrandField view={view} />
                </Col>
                <Col span={24}>
                    <CitationKinds view={view} />
                </Col>
                <Col span={24}>
                    <BrandSentiment view={view} />
                </Col>
            </Row>
        </section>
    );
}

const platformLabel = (engine: string) => (
    <>
        <EngineDot engine={engine} />
        <span className="pe-viz-text">{engineShort(engine)}</span>
    </>
);

function PlatformRates({ platforms }: { platforms: VisibilityPlatform[] }) {
    const rows = platforms.filter((p) => p.visibility.total > 0);
    const basis = (hits: number, total: number) => `${num(hits)} of ${num(total)} answers`;
    return (
        <ChartCard
            title="Named and linked, by platform"
            basis="Share of each platform's answers. The whisker is the 95% range."
            exportAs={{
                shape: "bars",
                series: ["c", "m"],
                colours: { c: ROLE.client, m: seriesColor(1) },
            }}
            exportText={{ basis: "Share of each platform's answers, with its 95% range." }}
            label="Share of answers that name the brand and share that link one of its pages, per platform, each with its 95% range."
            table={{
                rowKey: (p) => p.engine,
                rows,
                columns: [
                    { title: "Platform", key: "p", render: (p) => engineName(p.engine) },
                    {
                        title: "Linked",
                        key: "c",
                        align: "right",
                        kind: "rate",
                        value: (p) => rate(p.citations.rate, p.citations, p.citations),
                        render: (p) => pct(p.citations.rate),
                    },
                    {
                        title: "Likely",
                        key: "cb",
                        align: "right",
                        render: (p) => pctRange(p.citations.low, p.citations.high),
                    },
                    {
                        title: "Named",
                        key: "m",
                        align: "right",
                        kind: "rate",
                        value: (p) => rate(p.visibility.rate, p.visibility, p.visibility),
                        render: (p) => pct(p.visibility.rate),
                    },
                    {
                        title: "Likely",
                        key: "mb",
                        align: "right",
                        render: (p) => pctRange(p.visibility.low, p.visibility.high),
                    },
                    { title: "Answers", key: "n", align: "right", render: (p) => num(p.answers) },
                ],
            }}
        >
            <Legend
                items={[
                    { key: "c", label: "Linked to a page of yours", color: "var(--viz-ink-2)" },
                    {
                        key: "m",
                        label: "Named in the answer",
                        color: "var(--viz-ink-2)",
                        shape: "light",
                    },
                ]}
            />
            <RateBars
                rows={rows.map((p) => ({
                    key: p.engine,
                    label: platformLabel(p.engine),
                    labelText: engineName(p.engine),
                    color: engineColor(p.engine),
                    bars: [
                        {
                            name: "Linked",
                            value: p.citations.rate ?? null,
                            low: p.citations.low,
                            high: p.citations.high,
                            basis: basis(p.citations.hits, p.citations.total),
                        },
                        {
                            name: "Named",
                            value: p.visibility.rate ?? null,
                            low: p.visibility.low,
                            high: p.visibility.high,
                            basis: basis(p.visibility.hits, p.visibility.total),
                            tone: "light",
                        },
                    ],
                }))}
            />
        </ChartCard>
    );
}

function MentionShare({
    view,
    platforms,
}: {
    view: VisibilityOverview;
    platforms: VisibilityPlatform[];
}) {
    const rows = platforms.filter((p) => p.visibility.hits > 0);
    const total = view.headline.visibility.hits;
    return (
        <ChartCard
            title="Where your mentions come from"
            basis={`${num(total)} answers name the brand; each belongs to one platform.`}
            exportAs={{
                shape: "donut",
                series: ["h"],
                rowColour: (p) => engineColor(p.engine),
            }}
            exportText={{
                note: "A platform asked more often can hold a larger share at the same rate.",
            }}
            label="The answers that name the brand, split by the platform that gave them."
            empty="No answer names the brand in this period."
            note="A platform asked more often can hold a larger share at the same rate; compare rates in the chart beside this one."
            table={{
                rowKey: (p) => p.engine,
                rows,
                columns: [
                    { title: "Platform", key: "p", render: (p) => engineName(p.engine) },
                    {
                        title: "Answers naming you",
                        key: "h",
                        align: "right",
                        render: (p) => num(p.visibility.hits),
                    },
                    {
                        title: "Share of mentions",
                        key: "s",
                        align: "right",
                        render: (p) => pct(p.share_of_mentions),
                    },
                    {
                        title: "Answers asked",
                        key: "n",
                        align: "right",
                        render: (p) => num(p.answers),
                    },
                ],
            }}
        >
            <Donut
                unit="mentions"
                slices={rows.map((p) => ({
                    key: p.engine,
                    label: engineShort(p.engine),
                    value: p.visibility.hits,
                    color: engineColor(p.engine),
                }))}
            />
        </ChartCard>
    );
}

function NamedOrLinked({ view }: { view: VisibilityOverview }) {
    const overlap = useMemo(() => namedAndLinked(view.headline), [view.headline]);
    const sets = [
        { key: NAMED, label: "Named", color: ROLE.client },
        { key: LINKED, label: "Linked", color: seriesColor(1) },
    ];
    return (
        <ChartCard<OverlapRow>
            title="Named, linked, or both"
            basis={`${num(overlap.total)} answers. ${num(overlap.none)} neither name nor link the brand.`}
            exportAs={{ shape: "bars", series: ["c"] }}
            exportText={{
                note: "An answer that links you without naming you sends a click but no brand recall.",
            }}
            label="Answers grouped by whether they name the brand in the text, link one of its pages, or do both."
            note="An answer that links you without naming you sends a click but no brand recall. Circle sizes are not to scale; read the numbers."
            table={{
                rowKey: (r) => r.key,
                rows: overlap.total ? overlapRows(sets, overlap, "Neither named nor linked") : [],
                columns: [
                    { title: "Answers that are", key: "l", render: (r) => r.label },
                    { title: "Answers", key: "c", align: "right", render: (r) => num(r.count) },
                    { title: "Share", key: "s", align: "right", render: (r) => pct(r.share) },
                ],
            }}
        >
            <Venn sets={sets} overlap={overlap} unit="answers" />
        </ChartCard>
    );
}

function PairStates({ view }: { view: VisibilityOverview }) {
    const states = view.counters ? pairStates(view.counters) : [];
    const total = states.reduce((sum, s) => sum + s.value, 0);
    return (
        <ChartCard<PairState>
            title="Where each prompt stands"
            basis={`${num(total)} prompt and platform pairs with at least one answer.`}
            exportAs={{
                shape: "donut",
                series: ["c"],
                rowColour: (s) => PAIR_COLOR[s.key],
            }}
            label="Prompt and platform pairs split into those where the brand is present, those a rival holds without it, and those where neither appears."
            note="Present means named or linked in at least one answer of the pair."
            table={{
                rowKey: (s) => s.key,
                rows: total ? states : [],
                columns: [
                    { title: "State", key: "l", render: (s) => s.label },
                    { title: "Pairs", key: "c", align: "right", render: (s) => num(s.value) },
                    {
                        title: "Share",
                        key: "s",
                        align: "right",
                        render: (s) => pct(total ? s.value / total : null),
                    },
                ],
            }}
        >
            <Donut
                unit="pairs"
                slices={states.map((s) => ({
                    key: s.key,
                    label: s.label,
                    value: s.value,
                    color: PAIR_COLOR[s.key],
                }))}
            />
        </ChartCard>
    );
}

function TopicRates({ view }: { view: VisibilityOverview }) {
    const topics = useMemo(
        () =>
            [...topicsOnce(view)].sort(
                (a, b) =>
                    (b.visibility.rate ?? -1) - (a.visibility.rate ?? -1) || b.prompts - a.prompts,
            ),
        [view],
    );
    const open = view.counters?.open_field_topics ?? 0;
    return (
        <ChartCard<VisibilityTopic>
            title="Visibility by topic"
            basis="Share of each topic's answers that name the brand, highest first. The whisker is the 95% range."
            exportAs={{ shape: "bars", series: ["v"] }}
            exportText={{ basis: "Share of the topic's answers that name the brand." }}
            label="Share of answers that name the brand, per topic, highest first, each with its 95% range."
            empty="No topic has the brand or a rival in its answers in this period."
            note={
                open > 0
                    ? `${num(open)} topic${open === 1 ? "" : "s"} where neither the brand nor a rival appears ${open === 1 ? "is" : "are"} not drawn.`
                    : undefined
            }
            table={{
                rowKey: (t) => t.topic,
                rows: topics,
                columns: [
                    { title: "Topic", key: "t", render: (t) => t.topic },
                    { title: "Prompts", key: "p", align: "right", render: (t) => num(t.prompts) },
                    {
                        title: "Named in",
                        key: "v",
                        align: "right",
                        render: (t) =>
                            `${pct(t.visibility.rate)} (${num(t.visibility.hits)} of ${num(t.visibility.total)})`,
                    },
                    {
                        title: "Likely",
                        key: "b",
                        align: "right",
                        render: (t) => pctRange(t.visibility.low, t.visibility.high),
                    },
                    {
                        title: "Pairs a rival holds",
                        key: "o",
                        align: "right",
                        render: (t) => num(t.opportunity_pairs),
                    },
                ],
            }}
        >
            <RateBars
                rows={topics.map((t) => ({
                    key: t.topic,
                    label: (
                        <span className="pe-viz-text" title={t.topic}>
                            {t.topic}
                        </span>
                    ),
                    labelText: t.topic,
                    color: ROLE.client,
                    aside: `${num(t.prompts)} prompt${t.prompts === 1 ? "" : "s"}`,
                    bars: [
                        {
                            name: "Named",
                            value: t.visibility.total > 0 ? (t.visibility.rate ?? null) : null,
                            low: t.visibility.low,
                            high: t.visibility.high,
                            basis: [
                                `${num(t.visibility.hits)} of ${num(t.visibility.total)} answers`,
                                t.opportunity_pairs > 0 &&
                                    `${num(t.opportunity_pairs)} pairs held by a rival without you`,
                            ]
                                .filter(Boolean)
                                .join(" · "),
                        },
                    ],
                }))}
            />
        </ChartCard>
    );
}

function SourceBars({ view }: { view: VisibilityOverview }) {
    const [tab, setTab] = useState<"gaps" | "beside">("gaps");
    const gaps = tab === "gaps";
    const rows = useMemo(
        () => topSources(gaps ? view.source_opportunities : view.cited_sources),
        [gaps, view.source_opportunities, view.cited_sources],
    );
    const total = gaps
        ? (view.counters?.source_opportunities ?? 0)
        : (view.counters?.cited_sources ?? 0);
    const kinds = Object.keys(SOURCE_KIND).filter((k) => rows.some((r) => r.kind === k));
    return (
        <ChartCard<VisibilitySource>
            title={gaps ? "Sources cited where you are absent" : "Sources cited beside you"}
            basis={
                rows.length
                    ? `The ${num(rows.length)} most cited of ${num(total)} domains, by ${
                          gaps
                              ? "answers that neither name nor link the brand"
                              : "answers that also name the brand"
                      }.`
                    : undefined
            }
            exportAs={{
                shape: "bars",
                series: ["a"],
                rowColour: (r) => (SOURCE_KIND[r.kind] ?? SOURCE_KIND.other!).color,
            }}
            label="The most cited domains, ranked by the number of answers citing each, coloured by who owns the site."
            empty={
                gaps
                    ? "Every domain cited where the brand is absent is also cited beside it."
                    : "No answer that names the brand cites a source."
            }
            extra={
                <Segmented
                    size="small"
                    value={tab}
                    onChange={(v) => setTab(v as "gaps" | "beside")}
                    options={[
                        { value: "gaps", label: "Without you" },
                        { value: "beside", label: "Beside you" },
                    ]}
                />
            }
            table={{
                rowKey: (r) => r.domain,
                rows,
                columns: [
                    { title: "Domain", key: "d", render: (r) => r.domain },
                    {
                        title: "Owner",
                        key: "k",
                        render: (r) => (SOURCE_KIND[r.kind] ?? SOURCE_KIND.other!).label,
                    },
                    { title: "Answers", key: "a", align: "right", render: (r) => num(r.answers) },
                    { title: "Prompts", key: "p", align: "right", render: (r) => num(r.prompts) },
                    { title: "Pages", key: "u", align: "right", render: (r) => num(r.urls) },
                ],
            }}
        >
            <Legend
                items={kinds.map((k) => ({
                    key: k,
                    label: SOURCE_KIND[k]!.label,
                    color: SOURCE_KIND[k]!.color,
                }))}
            />
            <RankedBars
                wide
                rows={rows.map((r) => ({
                    key: r.domain,
                    label: <span className="pe-viz-text">{r.domain}</span>,
                    labelText: r.domain,
                    value: r.answers,
                    color: (SOURCE_KIND[r.kind] ?? SOURCE_KIND.other!).color,
                    detail: `${(SOURCE_KIND[r.kind] ?? SOURCE_KIND.other!).label} · ${num(r.prompts)} prompts · ${num(r.urls)} pages`,
                }))}
            />
        </ChartCard>
    );
}

function BrandField({ view }: { view: VisibilityOverview }) {
    const read = view.enrichment?.answers_read ?? 0;
    const readable = view.enrichment?.answers_readable ?? 0;
    const brands = useMemo(
        () => plottableBrands(view.discovered_brands, BRANDS_DRAWN),
        [view.discovered_brands],
    );
    const known = view.counters?.discovered_brands ?? brands.length;
    const statuses = (["rival", "pending"] as const).filter((s) =>
        brands.some((b) => (b.status === "rival" ? "rival" : "pending") === s),
    );
    const deepest = Math.max(...brands.map((b) => b.mean_order), 1);
    return (
        <ChartCard<VisibilityBrand>
            title="Brands the answers name"
            basis={
                read > 0
                    ? `${
                          known > brands.length
                              ? `The ${num(brands.length)} most named of ${num(known)}`
                              : num(brands.length)
                      } brands nobody configured, from the ${num(read)} of ${num(readable)} answers read for brands.`
                    : undefined
            }
            exportAs={{
                shape: "bars",
                series: ["a"],
                rowColour: (b) => brandStatus(b).color,
            }}
            exportText={{
                note: "Mean position is the order in which an answer names the brand; 1 is first.",
            }}
            label="Brands nobody configured, placed by the share of read answers naming each and by how early it appears; bubble size is the number of prompts."
            empty={
                read === 0
                    ? "No answer in this period has been read for brands yet. Reading is a paid, capped pass an owner starts."
                    : "The answers read name no brand beyond those configured."
            }
            note="Further right is named more often; higher is named earlier in the answer. The largest bubbles are named; the rest are in the table view."
            table={{
                rowKey: (b) => b.brand_key,
                rows: read > 0 ? brands : [],
                columns: [
                    { title: "Brand", key: "n", render: (b) => b.name },
                    { title: "Status", key: "s", render: (b) => brandStatus(b).label },
                    {
                        title: "Named in",
                        key: "a",
                        align: "right",
                        render: (b) =>
                            `${pct(b.answers.rate)} (${num(b.answers.hits)} of ${num(b.answers.total)})`,
                    },
                    {
                        title: "Mean position",
                        key: "o",
                        align: "right",
                        render: (b) => b.mean_order.toFixed(1),
                    },
                    { title: "Prompts", key: "p", align: "right", render: (b) => num(b.prompts) },
                ],
            }}
        >
            <Legend
                items={statuses.map((s) => ({
                    key: s,
                    label: BRAND_STATUS[s].label,
                    color: BRAND_STATUS[s].color,
                }))}
            />
            <Bubble
                invertY
                xLabel="Share of read answers naming the brand"
                yLabel="Mean position in the answer"
                xFormat={(v) => pct(v)}
                yFormat={(v) => (v === 0 ? "" : v.toFixed(v % 1 ? 1 : 0))}
                yMax={Math.ceil(deepest)}
                points={brands.map((b) => ({
                    key: b.brand_key,
                    label: b.name,
                    x: b.answers.rate ?? 0,
                    y: b.mean_order,
                    size: b.prompts,
                    color: brandStatus(b).color,
                    title: `${b.name}: named in ${pct(b.answers.rate)} of read answers (${num(b.answers.hits)} of ${num(b.answers.total)}) · mean position ${b.mean_order.toFixed(1)} · ${num(b.prompts)} prompts · ${brandStatus(b).label.toLowerCase()}`,
                }))}
            />
        </ChartCard>
    );
}

const OWNER_WORD: Record<MixRow["owner"], string> = {
    all: "All",
    client: "Yours",
    competitor: "Rival",
    third_party: "Third party",
};

/** "citations of SCIEX pages", "citations of third-party pages", "citations". */
function ownerPhrase(owner: MixOwner): string {
    if (owner.owner === "all") return "citations";
    if (owner.owner === "third_party") return "citations of third-party pages";
    return `citations of ${owner.label} pages`;
}

function CitationKinds({ view }: { view: VisibilityOverview }) {
    const mix = view.citation_mix;
    const grid = useMemo(() => citationGrid(mix), [mix]);
    const rows = useMemo(() => citationRows(mix), [mix]);
    const all = mix?.find((r) => r.owner === "all");
    const cover = view.enrichment;
    const unfiled = all?.types.find((t) => t.page_type === UNCLASSIFIED);
    const notes: string[] = [];
    if (unfiled) {
        notes.push(
            `${num(unfiled.citations)} citations (${num(unfiled.pages)} pages) are not classified: the address and title do not say what kind of page it is, and nothing is guessed.`,
        );
    }
    if (cover.pages_by_reader > 0) {
        notes.push(
            `${num(cover.pages_by_reader)} of ${num(cover.pages_cited)} pages were filed by the page reader, the rest by rule.`,
        );
    }
    if (grid && grid.hiddenRivals > 0) {
        notes.push(
            `${num(grid.hiddenRivals)} less cited ${grid.hiddenRivals === 1 ? "rival is" : "rivals are"} in the table only.`,
        );
    }
    return (
        <ChartCard<MixRow>
            title="Kinds of page cited"
            basis={
                all
                    ? `Each column is one owner's citations, split by kind of page. ${num(all.citations)} citations of ${num(all.pages)} pages in ${num(all.answers)} answers; a page counts once per answer.`
                    : undefined
            }
            exportAs="none"
            exportText={
                all && {
                    basis: `${num(all.citations)} citations of ${num(all.pages)} pages in ${num(all.answers)} answers; a page counts once per answer.`,
                    note: notes.filter((n) => !n.endsWith("in the table only.")).join(" "),
                }
            }
            label="Share of citations by kind of page: for all citations, for the brand's own pages, for each rival's pages and for third-party pages."
            empty="No answer in this period links to a page."
            note={notes.length ? notes.join(" ") : undefined}
            table={{
                rowKey: (r) => r.key,
                rows,
                columns: [
                    { title: "Owner", key: "o", render: (r) => r.name },
                    { title: "Whose page", key: "w", render: (r) => OWNER_WORD[r.owner] },
                    { title: "Kind of page", key: "k", render: (r) => r.label },
                    {
                        title: "Citations",
                        key: "c",
                        align: "right",
                        render: (r) => num(r.citations),
                    },
                    {
                        title: "Share of owner",
                        key: "s",
                        align: "right",
                        value: (r) => r.share,
                        kind: "percent",
                        render: (r) => shareText(r.share),
                    },
                    { title: "Pages", key: "p", align: "right", render: (r) => num(r.pages) },
                    {
                        title: "Most cited",
                        key: "e",
                        render: (r) => (
                            <span className="pe-viz-text" style={{ wordBreak: "break-all" }}>
                                {r.examples.join(", ")}
                            </span>
                        ),
                    },
                ],
            }}
        >
            {grid && (
                <div data-testid="citation-kinds">
                    <HeatGrid<MixKind, MixOwner>
                        rows={grid.kinds}
                        cols={grid.owners}
                        corner="Kind of page"
                        labelWidth={190}
                        wrapHeads
                        scale={["0%", shareText(grid.top)]}
                        cell={(kind, owner) => {
                            const entry = grid.cell(owner.key, kind.key);
                            const of = `${num(owner.citations)} ${ownerPhrase(owner)}`;
                            if (!entry) {
                                // None is drawn as an empty cell at the bottom of the
                                // scale: a grid of "0%" hides the cells that say something.
                                return { t: 0, text: "", title: `${kind.label}: none of ${of}` };
                            }
                            const eg = entry.examples[0] ? ` · e.g. ${entry.examples[0]}` : "";
                            return {
                                t: Math.min(1, entry.share / grid.top),
                                text: shareText(entry.share),
                                title: `${kind.label}: ${num(entry.citations)} of ${of} (${shareText(entry.share)}) · ${num(entry.pages)} ${entry.pages === 1 ? "page" : "pages"}${eg}`,
                            };
                        }}
                    />
                </div>
            )}
        </ChartCard>
    );
}

const SENTIMENT_COLORS = {
    negative: STATUS.critical,
    neutral: STATUS.neutral,
    positive: STATUS.good,
};

/** The server's figures: a share is printed here, never worked out again. */
const negativeShare = (r: VisibilitySentiment) => r.negative_share ?? 0;
const sentimentShares = (r: VisibilitySentiment) =>
    r.negative_share != null && r.neutral_share != null && r.positive_share != null
        ? { negative: r.negative_share, neutral: r.neutral_share, positive: r.positive_share }
        : undefined;

function BrandSentiment({ view }: { view: VisibilityOverview }) {
    const all = view.sentiment ?? [];
    const { shown, hiddenRivals, sentences } = useMemo(
        () => sentimentView(view.sentiment),
        [view.sentiment],
    );
    const cover = view.enrichment;
    const notes = ["Sentences where the name meant something else are left out of every share."];
    if (shown.some((r) => r.sentences < THIN_SENTIMENT)) {
        notes.push(
            `A brand with fewer than ${THIN_SENTIMENT} sentences can swing on one of them: read its counts, not its bar.`,
        );
    }
    if (hiddenRivals > 0) {
        notes.push(
            `${num(hiddenRivals)} less written-about ${hiddenRivals === 1 ? "rival is" : "rivals are"} in the table only.`,
        );
    }
    return (
        <ChartCard<VisibilitySentiment>
            title="How the answers describe each brand"
            basis={
                shown.length
                    ? `${num(sentences)} scored sentences, from ${num(cover.answers_scored)} of ${num(cover.answers_naming)} answers that name the brand or a rival. The number beside a name is its sentences.`
                    : undefined
            }
            exportAs={{
                shape: "stacked",
                series: ["n", "u", "o"],
                colours: {
                    n: SENTIMENT_COLORS.negative,
                    u: SENTIMENT_COLORS.neutral,
                    o: SENTIMENT_COLORS.positive,
                },
            }}
            label="Sentences about the brand and about each rival, split into negative, neutral and positive."
            empty="No sentence in this period has been scored for sentiment."
            note={notes.join(" ")}
            table={{
                rowKey: (r) => `${r.owner}|${r.brand}`,
                rows: all,
                columns: [
                    { title: "Brand", key: "b", render: (r) => r.brand },
                    {
                        title: "Whose",
                        key: "w",
                        render: (r) => (r.owner === "client" ? "The brand" : "Rival"),
                    },
                    { title: "Negative", key: "n", align: "right", render: (r) => num(r.negative) },
                    { title: "Neutral", key: "u", align: "right", render: (r) => num(r.neutral) },
                    { title: "Positive", key: "o", align: "right", render: (r) => num(r.positive) },
                    {
                        title: "Sentences",
                        key: "t",
                        align: "right",
                        render: (r) => num(r.sentences),
                    },
                    {
                        title: "Negative share",
                        key: "s",
                        align: "right",
                        value: (r) => (r.sentences > 0 ? negativeShare(r) : undefined),
                        kind: "percent",
                        render: (r) => (r.sentences > 0 ? shareText(negativeShare(r)) : "—"),
                    },
                    {
                        title: "Not about the brand",
                        key: "x",
                        align: "right",
                        render: (r) => num(r.not_about),
                    },
                    { title: "Answers", key: "a", align: "right", render: (r) => num(r.answers) },
                ],
            }}
        >
            {shown.length > 0 && (
                <div data-testid="brand-sentiment">
                    <Legend
                        items={[
                            { key: "n", label: "Negative", color: SENTIMENT_COLORS.negative },
                            { key: "u", label: "Neutral", color: SENTIMENT_COLORS.neutral },
                            { key: "p", label: "Positive", color: SENTIMENT_COLORS.positive },
                        ]}
                    />
                    <DivergingBars
                        unit="sentences"
                        colors={SENTIMENT_COLORS}
                        rows={shown.map((r) => ({
                            key: `${r.owner}|${r.brand}`,
                            label: (
                                <>
                                    <span className="pe-viz-text" title={r.brand}>
                                        {r.brand}
                                    </span>
                                    <small className="pe-viz-num pe-viz-count">
                                        {num(r.sentences)}
                                    </small>
                                </>
                            ),
                            labelText: r.brand,
                            negative: r.negative,
                            neutral: r.neutral,
                            positive: r.positive,
                            shares: sentimentShares(r),
                        }))}
                    />
                </div>
            )}
        </ChartCard>
    );
}
