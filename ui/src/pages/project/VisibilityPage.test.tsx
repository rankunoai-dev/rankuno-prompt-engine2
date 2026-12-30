import { http, HttpResponse } from "msw";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import type { VisibilityOverview } from "@/api/endpoints";
import visibilityFixture from "@/mocks/fixtures/visibility.json";
import { PROJECT_ID, PROJECT_2_ID, mockState } from "@/mocks/handlers";
import { server } from "@/mocks/server";

const route = (id: string) => `/projects/${id}/visibility`;

describe("visibility tab", () => {
    it("leads with the pooled rate, its counts and its band", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const tile = await screen.findByTestId("tile-Visibility");
        // 27 of 60 answers name the brand.
        expect(within(tile).getByText("45%")).toBeInTheDocument();
        expect(within(tile).getByText(/Named in 27 of 60 answers/)).toBeInTheDocument();
        expect(within(tile).getByText(/95% band 33–58%/)).toBeInTheDocument();
        // The platforms average 48%; shown because it differs from the pooled 45%.
        expect(within(tile).getByText(/Mean of platforms 48%/)).toBeInTheDocument();
        expect(
            within(tile).getByText(/Without branded prompts 38% \(19 of 50\)/),
        ).toBeInTheDocument();
        expect(screen.getByTestId("scope-line")).toHaveTextContent(
            "6 prompts · 18 pairs · 60 answers · 2 runs",
        );
    });

    it("says what the text recovered and what a reader must know first", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const mentions = await screen.findByTestId("tile-Mentions");
        expect(
            within(mentions).getByText(/In 10 of 18 prompt and platform pairs/),
        ).toBeInTheDocument();
        expect(within(mentions).getByText(/2 recovered from the answer text/)).toBeInTheDocument();
        const notes = screen.getByTestId("notes");
        expect(within(notes).getByText(/stored at capture says they do not/)).toBeInTheDocument();
        expect(within(notes).getByText(/2 runs are pooled/)).toBeInTheDocument();
    });

    it("breaks the headline down by platform", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = (await screen.findByText("By platform")).closest(".ant-card") as HTMLElement;
        const rows = card.querySelectorAll(".ant-table-tbody tr.ant-table-row");
        expect(rows.length).toBe(3);
        const chatgpt = rows[0] as HTMLElement;
        expect(within(chatgpt).getByText("ChatGPT Search")).toBeInTheDocument();
        expect(within(chatgpt).getByText("63%")).toBeInTheDocument();
        expect(within(chatgpt).getByText("56%")).toBeInTheDocument();
    });

    it("opens on the opportunities and lists who is there instead", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("prompts");
        expect(
            within(card).getByText("Which spend analytics platform should I buy?"),
        ).toBeInTheDocument();
        expect(within(card).getByText("Opportunities (5)")).toBeInTheDocument();
        // Two rows came back and five exist: the cut is said, not hidden.
        expect(within(card).getByText(/Showing the first 2 of 5 pairs/)).toBeInTheDocument();
        expect(within(card).getByText(/3 more pairs name neither/)).toBeInTheDocument();
        // Six rivals in one answer: four are shown and the rest are folded away.
        expect(within(card).getByText("Jaggaer")).toBeInTheDocument();
        expect(within(card).getByText("+2 more")).toBeInTheDocument();
        expect(within(card).queryByText("Zycus")).not.toBeInTheDocument();

        fireEvent.click(within(card).getByText("Performing (10)"));
        expect(
            await within(card).findByText("What is the best procurement software?"),
        ).toBeInTheDocument();
        expect(within(card).getByText("branded")).toBeInTheDocument();
        expect(within(card).getByText("task")).toBeInTheDocument();
    });

    it("keeps an absent vendor figure apart from a zero", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("sources");
        // g2.com has traffic on file; the trade magazine was looked up and has none.
        expect(within(card).getByText("7,600,000")).toBeInTheDocument();
        expect(within(card).getByText("no data")).toBeInTheDocument();
        fireEvent.click(within(card).getByText("Cited beside you (38)"));
        expect(await within(card).findByText("yours")).toBeInTheDocument();
        expect(within(card).getByText("rival")).toBeInTheDocument();
        expect(within(card).getByText("search engine")).toBeInTheDocument();
        // Two domains were never looked up: a dash, never 0.
        expect(within(card).queryByText("0")).not.toBeInTheDocument();
    });

    it("lists topics, pages and the brands nobody configured", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const performing = await screen.findByTestId("performing-topics");
        expect(within(performing).getByText("Source to pay")).toBeInTheDocument();
        const gaps = screen.getByTestId("topic-opportunities");
        expect(within(gaps).getByText("4 · 2 prompts")).toBeInTheDocument();
        // One keyword sits behind both sections, so both say their figure overlaps.
        expect(within(performing).getAllByText("shared keyword").length).toBe(2);
        expect(within(gaps).getAllByText("shared keyword").length).toBe(2);
        const pages = screen.getByTestId("cited-pages");
        expect(within(pages).getByText("gep.com/software/gep-smart")).toHaveAttribute(
            "href",
            "https://gep.com/software/gep-smart",
        );
        // each of the brand's pages says what kind of page it is
        expect(within(pages).getByText("Product / service page")).toBeInTheDocument();
        expect(within(pages).getByText("Blog / article")).toBeInTheDocument();
        const brands = screen.getByTestId("discovered-brands");
        expect(within(brands).getByText("Ivalua")).toBeInTheDocument();
        expect(within(brands).getByText("accepted rival")).toBeInTheDocument();
        expect(within(brands).getByText(/40 of 58 answers read for brands/)).toBeInTheDocument();
        expect(within(brands).getByText(/Showing the first 2 of 17 brands/)).toBeInTheDocument();
    });

    it("labels demand as an estimate and says what it rests on", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const tile = await screen.findByTestId("tile-AI-adjusted volume");
        expect(within(tile).getByText("1,755")).toBeInTheDocument();
        expect(
            within(tile).getByText(/Estimate: 5,400 monthly searches over 2 keywords/),
        ).toBeInTheDocument();
        expect(within(tile).getByText(/Estimated audience when named: 766/)).toBeInTheDocument();
        expect(within(tile).getByText(/Volume on file for 3 of 6 prompts/)).toBeInTheDocument();
        const notes = screen.getByTestId("notes");
        expect(within(notes).getByText(/a model, not a measurement/)).toBeInTheDocument();
        expect(within(notes).getByText(/counted once in every total/)).toBeInTheDocument();

        // Each platform carries its own share of that estimate.
        const platforms = (await screen.findByText("By platform")).closest(
            ".ant-card",
        ) as HTMLElement;
        expect(within(platforms).getByText("621 · 388 reached")).toBeInTheDocument();
    });

    it("shows whose volume a prompt carries, and when it is shared", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("prompts");
        // The opportunity takes its volume from the keyword it was imported under.
        expect(within(card).getByText("2,500")).toBeInTheDocument();
        expect(within(card).getByText("shared by 2")).toBeInTheDocument();
        expect(within(card).getByText("25")).toBeInTheDocument();

        fireEvent.click(within(card).getByText("Performing (10)"));
        // The pipeline's keyword is named; a prompt the vendor has nothing for says so.
        expect(await within(card).findByText("2,900")).toBeInTheDocument();
        expect(within(card).getByText("best procurement software")).toBeInTheDocument();
        expect(within(card).getByText("334")).toBeInTheDocument();
        expect(within(card).getAllByText("no data").length).toBe(2);
    });

    it("says how far the traffic lookup has reached", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("sources");
        expect(
            within(card).getByText(
                /Organic traffic looked up for 4 of 6 cited domains \(Semrush US\), fetched/,
            ),
        ).toBeInTheDocument();
    });

    it("asks the server again when the period changes", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });
        await screen.findByTestId("tile-Visibility");
        const before = mockState.visibilityCalls.length;
        expect(mockState.visibilityCalls.at(-1)).toEqual({ period: "latest", engines: [] });

        // AntD puts the label on two nodes and renders options in a portal, so
        // both are found by structure rather than by role.
        const selector = screen.getByTestId("period-select").querySelector(".ant-select-selector");
        fireEvent.mouseDown(selector as Element);
        const option = await waitFor(() => {
            const found = document.querySelector('.ant-select-item-option[title="All runs"]');
            if (!found) throw new Error("the option list has not opened");
            return found;
        });
        fireEvent.click(option);

        await waitFor(() => expect(mockState.visibilityCalls.length).toBe(before + 1));
        expect(mockState.visibilityCalls.at(-1)).toEqual({ period: "all", engines: [] });
    });

    it("shows an empty period as empty, with the reason", async () => {
        renderApp(<App />, { route: route(PROJECT_2_ID) });

        expect(
            await screen.findByText("No stored answer in this period for the platforms chosen."),
        ).toBeInTheDocument();
        expect(
            screen.getByText("No run has been recorded for this line of business yet."),
        ).toBeInTheDocument();
        expect(screen.queryByTestId("tile-Visibility")).not.toBeInTheDocument();
    });

    it("draws the dashboard from the same counts as the tiles", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const charts = await screen.findByTestId("visibility-charts");
        // 27 named and 15 linked, 3 of them linked without a name, of 60 answers
        const both = within(charts).getByRole("group", {
            name: /whether they name the brand in the text, link one of its pages/,
        });
        expect(within(both).getByLabelText("Named only: 15 answers (25%)")).toBeInTheDocument();
        expect(
            within(both).getByLabelText("Named and Linked: 12 answers (20%)"),
        ).toBeInTheDocument();
        expect(within(both).getByLabelText("Linked only: 3 answers (5%)")).toBeInTheDocument();
        expect(
            within(charts).getByText(/60 answers\. 30 neither name nor link/),
        ).toBeInTheDocument();
        // the three pair states add up to the 18 pairs of the scope line
        expect(
            within(charts).getByLabelText("You are present: 10 of 18 pairs (56%)"),
        ).toBeInTheDocument();
        expect(
            within(charts).getByLabelText("A rival is, you are not: 5 of 18 pairs (28%)"),
        ).toBeInTheDocument();
        expect(
            within(charts).getByLabelText("Neither appears: 3 of 18 pairs (17%)"),
        ).toBeInTheDocument();
        // a platform's rate carries the band stored with it
        expect(
            within(charts).getByLabelText(/^ChatGPT Search, named 63% · likely \d+–\d+%$/),
        ).toBeInTheDocument();
        // the same figures are reachable without the drawing
        const rates = within(charts)
            .getByText("Named and linked, by platform")
            .closest(".ant-card") as HTMLElement;
        fireEvent.click(within(rates).getByRole("button", { name: "Table view" }));
        expect(rates.querySelectorAll(".ant-table-tbody tr.ant-table-row")).toHaveLength(3);
    });

    it("splits citations by kind of page, for the brand, its rivals and everyone else", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const charts = await screen.findByTestId("visibility-charts");
        const card = within(charts)
            .getByText("Kinds of page cited")
            .closest(".ant-card") as HTMLElement;
        expect(
            within(card).getByText(/40 citations of 16 pages in 30 answers/),
        ).toBeInTheDocument();
        const grid = within(card).getByTestId("citation-kinds");
        const headings = [...grid.querySelectorAll("thead th")].map((th) => th.textContent);
        expect(headings).toEqual([
            "Kind of page",
            "All citations",
            "GEP",
            "Coupa",
            "Third parties",
        ]);
        // 8 of GEP's 12 citations are its product page; 10 of 22 third-party ones are listicles
        expect(
            within(grid).getByLabelText(
                "Product / service page: 8 of 12 citations of GEP pages (67%) · 1 page · e.g. gep.com/software/gep-smart",
            ),
        ).toHaveTextContent("67%");
        expect(
            within(grid).getByLabelText(
                /^Listicle \/ comparison: 10 of 22 citations of third-party pages \(45%\) · 4 pages/,
            ),
        ).toBeInTheDocument();
        expect(
            within(grid).getByLabelText("Listicle / comparison: none of 12 citations of GEP pages"),
        ).toHaveTextContent("");
        // what could not be filed is said, and is its own row, never "Other"
        expect(
            within(card).getByText(/3 citations \(2 pages\) are not classified/),
        ).toBeInTheDocument();
        expect(
            within(card).getByText(/1 of 16 pages were filed by the page reader/),
        ).toBeInTheDocument();
        const rows = [...grid.querySelectorAll("tbody th")].map((th) => th.textContent);
        expect(rows[rows.length - 1]).toBe("Not classified");
        expect(rows).not.toContain("Other");
        // the same figures as a table, every owner and kind
        fireEvent.click(within(card).getByRole("button", { name: "Table view" }));
        await waitFor(() =>
            expect(card.querySelectorAll(".ant-table-tbody tr.ant-table-row")).toHaveLength(12),
        );
        // 14 rows in all: the last two are on a second page, not dropped
        expect(card.querySelector(".ant-pagination-item-2")).not.toBeNull();
    });

    it("shows how the answers describe the brand and each rival", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const charts = await screen.findByTestId("visibility-charts");
        const card = within(charts)
            .getByText("How the answers describe each brand")
            .closest(".ant-card") as HTMLElement;
        expect(
            within(card).getByText(/70 scored sentences, from 24 of 30 answers/),
        ).toBeInTheDocument();
        const bars = within(card).getByTestId("brand-sentiment");
        // 4 of GEP's 40 sentences are negative, 3 of Coupa's 24
        expect(within(bars).getByLabelText("GEP, negative 10%")).toBeInTheDocument();
        expect(within(bars).getByLabelText("Coupa, negative 13%")).toBeInTheDocument();
        expect(within(bars).getByLabelText("JAGGAER, positive 33%")).toBeInTheDocument();
        // a brand whose only sentences meant something else has no bar
        expect(within(bars).queryByText("Ariba")).not.toBeInTheDocument();
        // six sentences is too few to read a bar from, and the card says so
        expect(within(card).getByText(/fewer than 10 sentences/)).toBeInTheDocument();
        // the table keeps every brand, the one with nothing scored included
        fireEvent.click(within(card).getByRole("button", { name: "Table view" }));
        await waitFor(() =>
            expect(card.querySelectorAll(".ant-table-tbody tr.ant-table-row")).toHaveLength(4),
        );
        const ariba = within(card).getByText("Ariba").closest("tr") as HTMLElement;
        expect(within(ariba).getByText("—")).toBeInTheDocument();
    });

    it("prints the server's sentiment shares instead of dividing the counts", async () => {
        // Shares that the counts do not give: only the server can have said them.
        const view = structuredClone(visibilityFixture) as unknown as VisibilityOverview;
        Object.assign(view.sentiment![0]!, {
            negative_share: 0.42,
            neutral_share: 0.3,
            positive_share: 0.28,
        });
        server.use(
            http.get(`/api/projects/${PROJECT_ID}/visibility`, () => HttpResponse.json(view)),
        );
        renderApp(<App />, { route: route(PROJECT_ID) });

        const charts = await screen.findByTestId("visibility-charts");
        const card = within(charts)
            .getByText("How the answers describe each brand")
            .closest(".ant-card") as HTMLElement;
        const bars = within(card).getByTestId("brand-sentiment");
        // GEP's counts are 4 negative of 40, which would be 10%
        expect(within(bars).getByLabelText("GEP, negative 42%")).toBeInTheDocument();
        expect(within(bars).getByLabelText("GEP, positive 28%")).toBeInTheDocument();
        expect(within(bars).queryByLabelText("GEP, negative 10%")).not.toBeInTheDocument();
        fireEvent.click(within(card).getByRole("button", { name: "Table view" }));
        await waitFor(() =>
            expect(card.querySelectorAll(".ant-table-tbody tr.ant-table-row")).toHaveLength(4),
        );
        const gep = within(card).getByText("GEP").closest("tr") as HTMLElement;
        expect(within(gep).getByText("42%")).toBeInTheDocument();
    });

    it("draws no dashboard for an empty period", async () => {
        renderApp(<App />, { route: route(PROJECT_2_ID) });

        await screen.findByText("No stored answer in this period for the platforms chosen.");
        expect(screen.queryByTestId("visibility-charts")).not.toBeInTheDocument();
    });
});
