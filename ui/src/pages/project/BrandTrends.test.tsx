/**
 * Brand performance over time (ADR 0040), read through the page: the gap that
 * is not a zero, the period that is not like for like, and what each switch
 * asks the server for.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { App } from "@/App";
import type { BrandTrend } from "@/api/endpoints";
import trendFixture from "@/mocks/fixtures/brand_trend.json";
import { PROJECT_ID, PROJECT_2_ID, mockState } from "@/mocks/handlers";
import { server } from "@/mocks/server";
import { renderApp } from "@/test/render";

const route = (id: string) => `/projects/${id}/brands`;
const TITLES = [
    "Named in answers over time",
    "Share of mentions over time",
    "Average place over time",
    "Links to its site over time",
];

async function section() {
    const found = await screen.findByTestId("brand-trends");
    await within(found).findByText(TITLES[0]!);
    return found;
}
const cardOf = (within_: HTMLElement, title: string) =>
    within(within_).getByText(title).closest(".ant-card") as HTMLElement;
const rowOf = (card: HTMLElement, text: string) =>
    within(card).getByText(text).closest("tr") as HTMLElement;

/** AntD renders options in a portal: find the open list's option by its title. */
async function choose(testId: string, option: string) {
    fireEvent.mouseDown(screen.getByTestId(testId).querySelector(".ant-select-selector")!);
    const found = await waitFor(() => {
        const item = document.querySelector(`.ant-select-item-option[title="${option}"]`);
        if (!item) throw new Error("the option list has not opened");
        return item;
    });
    fireEvent.click(found);
}

describe("brand performance over time", () => {
    it("draws four figures over the same periods, and a week nobody ran in as a gap", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const trends = await section();
        for (const title of TITLES) expect(within(trends).getByText(title)).toBeInTheDocument();
        expect(screen.getByTestId("trend-scope")).toHaveTextContent(
            "5 weeks with a run · 96 answers · 6 questions",
        );
        expect(mockState.brandTrendCalls.at(-1)).toEqual({
            grain: "week",
            matched: false,
            from: null,
            to: null,
            engines: [],
            topic: null,
            names: null,
        });

        // A week nobody ran in is printed as no run, never as a zero.
        expect(
            within(screen.getByTestId("trend-notes")).getByText(/drawn as a gap, not as zero/),
        ).toBeInTheDocument();
        const card = cardOf(trends, TITLES[0]!);
        expect(card).toHaveTextContent("A break in a line is a week with no run, not a zero.");
        fireEvent.click(within(card).getByText("Table view"));
        const gap = rowOf(card, "17 Aug 2026");
        expect(gap).toHaveTextContent("no run");
        expect(gap).not.toHaveTextContent("%");
        expect(rowOf(card, "7 Sep 2026")).toHaveTextContent("50% (12 of 24)");
        // A brand no answer named that week is a real zero, and is printed as one.
        expect(rowOf(card, "3 Aug 2026")).toHaveTextContent("0% (0 of 16)");
    });

    it("marks a week that is not like for like", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const trends = await section();
        const card = cardOf(trends, TITLES[0]!);
        expect(within(card).getByText("Scope changed")).toBeInTheDocument();
        expect(within(card).getByText("Questions or platforms changed")).toBeInTheDocument();
        expect(
            card.querySelector('[aria-label*="2 questions added; Perplexity added"]'),
        ).not.toBeNull();
        expect(
            card.querySelector('[aria-label*="Week 34 · 17–23 Aug 2026 · no run"]'),
        ).not.toBeNull();
    });

    it("on the Sentiment tab, says not scored instead of zero for both tones", async () => {
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/sentiment` });

        const trends = await screen.findByTestId("brand-trends");
        await within(trends).findByText("Positive sentences over time");
        const negative = cardOf(trends, "Negative sentences over time");
        expect(negative).toHaveTextContent("so not drawn: SAP Ariba, Ivalua.");
        const scored = cardOf(trends, "Positive sentences over time");
        expect(scored).toHaveTextContent(
            "Not scored in any period, so not drawn: SAP Ariba, Ivalua.",
        );
        // Four scored sentences make a point one sentence can move by a quarter.
        expect(scored).toHaveTextContent(
            "Some points rest on fewer than 10 scored sentences, where one sentence moves the line (GEP, Coupa)",
        );
        fireEvent.click(within(scored).getByText("Table view"));
        const newest = rowOf(scored, "7 Sep 2026");
        expect(newest).toHaveTextContent("64% (7 of 11)");
        expect(newest).toHaveTextContent("not scored");
        expect(newest).not.toHaveTextContent("0%");
    });

    it("draws the rivals the reader keeps, by month, for the same questions only", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const trends = await section();
        fireEvent.click(within(trends).getByText("Monthly"));
        await waitFor(() => expect(mockState.brandTrendCalls.at(-1)?.grain).toBe("month"));
        await waitFor(() =>
            expect(screen.getByTestId("trend-scope")).toHaveTextContent("2 months with a run"),
        );
        const card = cardOf(trends, TITLES[0]!);
        fireEvent.click(within(card).getByText("Table view"));
        expect(rowOf(card, "Sep 2026")).toHaveTextContent("50% (12 of 24)");

        fireEvent.click(within(trends).getByRole("switch", { name: "Same questions only" }));
        await waitFor(() =>
            expect(mockState.brandTrendCalls.at(-1)).toMatchObject({
                grain: "month",
                matched: true,
            }),
        );
        await waitFor(() => expect(card).toHaveTextContent("Same questions only."));

        fireEvent.click(within(card).getByText("Chart view"));
        const legend = () => card.querySelector(".pe-viz-legend") as HTMLElement;
        expect(legend()).toHaveTextContent("GEP (you)");
        expect(legend()).toHaveTextContent("Ivalua");
        // Choosing a rival that is already drawn takes it off the charts.
        await choose("trend-rivals", "Ivalua");
        await waitFor(() => expect(legend()).not.toHaveTextContent("Ivalua"));
        expect(legend()).toHaveTextContent("GEP (you)");
        expect(legend()).toHaveTextContent("Coupa");
    });

    it("follows the page's filters but not its period", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });
        await section();
        const asked = mockState.brandTrendCalls.length;

        await choose("period-select", "Week 37 · 7–13 Sep 2026");
        await waitFor(() => expect(mockState.brandCalls.at(-1)?.period).toBe("2026-W37"));
        expect(mockState.brandTrendCalls).toHaveLength(asked);

        await choose("topic-select", "Pricing");
        await waitFor(() => expect(mockState.brandTrendCalls.at(-1)?.topic).toBe("Pricing"));
        expect(mockState.brandCalls.at(-1)).toMatchObject({ period: "2026-W37", topic: "Pricing" });
    });

    it("reads between two days once they make a span", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });
        await section();

        await choose("period-select", "Between two days");
        fireEvent.change(await screen.findByLabelText("First day"), {
            target: { value: "2026-09-01" },
        });
        await waitFor(() =>
            expect(mockState.brandCalls.at(-1)).toMatchObject({ from: "2026-09-01", to: null }),
        );
        await waitFor(() => expect(mockState.brandTrendCalls.at(-1)?.from).toBe("2026-09-01"));

        // A last day before the first is not sent: the server would refuse it.
        const sent = mockState.brandCalls.length;
        fireEvent.change(screen.getByLabelText("Last day"), { target: { value: "2026-08-01" } });
        expect(await screen.findByTestId("days-error")).toBeInTheDocument();
        expect(mockState.brandCalls).toHaveLength(sent);

        fireEvent.change(screen.getByLabelText("Last day"), { target: { value: "2026-09-30" } });
        await waitFor(() =>
            expect(mockState.brandCalls.at(-1)).toMatchObject({
                from: "2026-09-01",
                to: "2026-09-30",
            }),
        );
        expect(screen.queryByTestId("days-error")).toBeNull();
        await waitFor(() => expect(mockState.brandTrendCalls.at(-1)?.to).toBe("2026-09-30"));

        // Choosing a named period again drops the days.
        await choose("period-select", "All runs");
        await waitFor(() =>
            expect(mockState.brandCalls.at(-1)).toMatchObject({
                period: "all",
                from: null,
                to: null,
            }),
        );
        expect(screen.queryByLabelText("First day")).toBeNull();
    });

    it("says there is no trend yet when one period holds a run", async () => {
        const whole = trendFixture as unknown as BrandTrend;
        const note =
            "Only one week holds a run, so there is no trend yet. The next run gives the first comparison.";
        server.use(
            http.get("/api/projects/:id/brand-performance/trend", () =>
                HttpResponse.json({
                    ...whole,
                    points: whole.points.slice(-1),
                    brands: whole.brands.map((b) => ({ ...b, points: b.points.slice(-1) })),
                    changes: [],
                    notes: [note],
                } satisfies BrandTrend),
            ),
        );
        renderApp(<App />, { route: route(PROJECT_ID) });

        const state = await screen.findByTestId("no-trend");
        expect(state).toHaveTextContent("No trend yet");
        expect(state).toHaveTextContent(note);
        const trends = screen.getByTestId("brand-trends");
        expect(within(trends).queryByText(TITLES[0]!)).toBeNull();
        expect(screen.queryByTestId("trend-rivals")).toBeNull();
    });

    it("says why when the trend cannot be read, and keeps the page", async () => {
        server.use(
            http.get("/api/projects/:id/brand-performance/trend", () =>
                HttpResponse.json({ detail: "The trend is not available." }, { status: 500 }),
            ),
        );
        renderApp(<App />, { route: route(PROJECT_ID) });

        const trends = await screen.findByTestId("brand-trends");
        expect(await within(trends).findByText("The trend is not available.")).toBeInTheDocument();
        expect(screen.getByTestId("tracked-brands")).toBeInTheDocument();
    });

    it("says nothing where the page has nothing to compare", async () => {
        renderApp(<App />, { route: route(PROJECT_2_ID) });

        await screen.findByText("No stored answer to compare in this period with these filters.");
        await waitFor(() => expect(screen.queryByTestId("brand-trends")).toBeNull());
    });
});
