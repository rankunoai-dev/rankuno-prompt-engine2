/**
 * The Sentiment tab (ADR 0044): two rates with their counts, a brand nobody
 * scored named in words, and every sentence findable.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { App } from "@/App";
import type { BrandSentimentView } from "@/api/endpoints";
import fixture from "@/mocks/fixtures/brand_sentiment.json";
import { PROJECT_ID, PROJECT_2_ID, mockState } from "@/mocks/handlers";
import { server } from "@/mocks/server";
import { renderApp } from "@/test/render";
import { Sentences, SentimentSources } from "./sentiment/SentimentTables";
import { SentimentCharts } from "./sentiment/SentimentCharts";

const route = (id: string) => `/projects/${id}/sentiment`;
const view = fixture as unknown as BrandSentimentView;
const cardOf = (title: string) => screen.getByText(title).closest(".ant-card") as HTMLElement;
const rows = (card: HTMLElement) => card.querySelectorAll(".ant-table-tbody tr.ant-table-row");

describe("sentiment tab", () => {
    it("holds the figures, the trend, the themes and the sentences in one place", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const headline = await screen.findByTestId("sentiment-headline");
        expect(headline).toHaveTextContent("63.6%7 of 11 sentences");
        expect(headline).toHaveTextContent("9.1%1 of 11 sentences");
        expect(headline).toHaveTextContent("in 11 of the 12 answers naming it");
        expect(within(screen.getByTestId("notes")).getByText(/not been read/)).toBeInTheDocument();

        const trend = screen.getByTestId("brand-trends");
        expect(await within(trend).findByText("Positive sentences over time")).toBeInTheDocument();
        expect(within(trend).getByText("Negative sentences over time")).toBeInTheDocument();
        expect(within(trend).queryByText("Named in answers over time")).toBeNull();
        await waitFor(() => expect(mockState.brandThemeCalls.length).toBeGreaterThan(0));

        expect(screen.getByTestId("sentiment-phrases")).toHaveTextContent("Listing 6 of 7");
        const tile = screen.getByTestId("sentiment-PERPLEXITY");
        expect(tile).toHaveTextContent("50% positive · 25% negative of 4 sentences");
        expect(tile).toHaveTextContent("steep learning curve");
        expect(mockState.brandSentimentCalls.at(-1)).toEqual({
            period: "latest",
            engines: [],
            topic: null,
            names: null,
        });
    });

    it("prints the server's shares and names a brand nobody scored", () => {
        const sent = structuredClone(view);
        // A share the counts do not give: only the server can have said it.
        sent.brands[0]!.tally.critical.rate = 0.42;
        renderApp(<SentimentCharts view={sent} />);

        const card = cardOf("Sentiment by brand");
        expect(within(card).getByLabelText("GEP, negative 42%")).toBeInTheDocument();
        expect(within(card).getByText(/Not scored, so not drawn: SAP Ariba, Ivalua/)).toBeVisible();
        expect(within(card).queryByLabelText(/^SAP Ariba/)).toBeNull();
        expect(within(card).getByText(/fewer than 10 sentences/)).toBeInTheDocument();
    });

    it("finds a sentence by brand, tone and words, the brand's criticism first", async () => {
        renderApp(<Sentences view={view} />);

        const card = screen.getByTestId("sentiment-sentences");
        expect(rows(card)[0]).toHaveTextContent("steep learning curve");
        expect(rows(card)[0]).toHaveTextContent("Is GEP SMART a good procurement suite?");
        expect(within(card).getAllByText("reviews.example")[0]).toHaveAttribute(
            "href",
            "https://reviews.example/gep",
        );
        fireEvent.click(within(card).getByText("Neutral (4)"));
        await waitFor(() => expect(rows(card)).toHaveLength(4));
        fireEvent.change(within(card).getByLabelText(/^Search the sentences/), {
            target: { value: "COUPA" },
        });
        // One sentence says it; the other answers a question that does.
        await waitFor(() => expect(rows(card)).toHaveLength(2));
    });

    it("keeps cited beside apart from linked to", () => {
        renderApp(<SentimentSources view={view} />);

        const card = screen.getByTestId("sentiment-sources");
        expect(rows(card)[0]).toHaveTextContent("1 of 4");
        expect(rows(card)[0]).toHaveTextContent("1 negative · 0 neutral · 1 positive");
        expect(card).toHaveTextContent("linked a page to 3 of the 11 sentences");
    });

    it("says nothing was scored instead of drawing zeros", async () => {
        const none: BrandSentimentView = {
            ...structuredClone(view),
            brands: [],
            sentences: [],
            total_sentences: 0,
            not_scored: ["GEP", "Coupa"],
        };
        server.use(
            http.get("/api/projects/:id/brand-performance/sentiment", () =>
                HttpResponse.json(none),
            ),
        );
        renderApp(<App />, { route: route(PROJECT_ID) });

        expect(await screen.findByText(/No sentence has been scored/)).toBeInTheDocument();
        expect(screen.queryByTestId("sentiment-headline")).toBeNull();
    });

    it("says why when there is no answer to read", async () => {
        renderApp(<App />, { route: route(PROJECT_2_ID) });

        expect(await screen.findByText(/No stored answer in this period/)).toBeInTheDocument();
        expect(screen.getByTestId("notes")).toHaveTextContent("Nothing to read");
    });
});
