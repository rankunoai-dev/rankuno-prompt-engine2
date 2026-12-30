import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import { PROJECT_ID, PROJECT_2_ID, mockState } from "@/mocks/handlers";

const route = (id: string) => `/projects/${id}/brands`;
const rowOf = (card: HTMLElement, text: string) =>
    within(card).getByText(text).closest("tr") as HTMLElement;

/** AntD puts the label on two nodes and renders options in a portal: find both by structure. */
async function choose(testId: string, option: string) {
    fireEvent.mouseDown(screen.getByTestId(testId).querySelector(".ant-select-selector")!);
    const found = await waitFor(() => {
        const item = document.querySelector(`.ant-select-item-option[title="${option}"]`);
        if (!item) throw new Error("the option list has not opened");
        return item;
    });
    fireEvent.click(found);
}

describe("brand performance tab", () => {
    it("compares every tracked brand over the same answers", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("tracked-brands");
        expect(screen.getByTestId("scope-line")).toHaveTextContent(
            "6 questions · 24 answers · 1 run",
        );
        const own = rowOf(card, "GEP");
        expect(within(own).getByText("you")).toBeInTheDocument();
        // Named in 12 of 24 answers: a third of the 36 tracked mentions.
        expect(own).toHaveTextContent("50% · 12 of 24");
        expect(own).toHaveTextContent("33.3%");
        expect(own).toHaveTextContent("first in 8 of 12");
        expect(own).toHaveTextContent("64% · 7 of 11");
    });

    it("says not scored where nobody read the sentences, never a zero", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("tracked-brands");
        const ariba = rowOf(card, "SAP Ariba");
        expect(within(ariba).getByText("Not scored")).toBeInTheDocument();
        expect(ariba).not.toHaveTextContent("0% ·");
        expect(within(screen.getByTestId("notes")).getByText(/not been read/)).toBeInTheDocument();
        const charts = screen.getByTestId("brand-charts");
        expect(
            within(charts).getByText(/Not scored, so not drawn: SAP Ariba, Ivalua/),
        ).toBeInTheDocument();
    });

    it("keeps unreviewed names out of the table and says so", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const note = await screen.findByTestId("unreviewed");
        expect(note).toHaveTextContent("1 more name was found in the 3 answers read");
        expect(note).toHaveTextContent("Zycus");
        expect(within(screen.getByTestId("tracked-brands")).queryByText("Zycus")).toBeNull();
    });

    it("lists the questions a rival is winning first and filters by standing", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("questions");
        const rows = () => card.querySelectorAll("tr.ant-table-row");
        expect(rows().length).toBe(6);
        expect(rows()[0]).toHaveTextContent("How much does procurement software cost?");
        expect(rows()[0]).toHaveTextContent("Rivals only");
        expect(rows()[0]).toHaveTextContent("not settled");
        expect(
            within(rowOf(card, "What are the best Coupa alternatives?")).getByText("names a rival"),
        ).toBeInTheDocument();

        fireEvent.click(within(card).getByText("You are ahead (2)"));
        await waitFor(() => expect(rows().length).toBe(2));
        expect(within(card).queryByText("How much does procurement software cost?")).toBeNull();
    });

    it("opens a question into its platforms, order and sentiment", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("questions");
        const row = rowOf(card, "What is the best procurement software?");
        fireEvent.click(row.querySelector(".ant-table-row-expand-icon")!);
        const detail = await within(card).findByText("Brands named, in order of how often");
        const inner = detail.closest(".ant-table") as HTMLElement;
        expect(inner.querySelectorAll("tbody tr.ant-table-row").length).toBe(3);
        expect(inner).toHaveTextContent("1 of 1 favourable");
    });

    it("keeps a search engine's own links out of the sources", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });

        const card = await screen.findByTestId("sources");
        expect(within(card).queryByText(/google\.com/)).toBeNull();
        expect(screen.getByTestId("platform-links")).toHaveTextContent("Google Maps 1");
        const own = rowOf(card, "gep.com");
        expect(within(own).getByText("yours")).toBeInTheDocument();
        expect(own).toHaveTextContent("8 · 22.2%");

        fireEvent.click(within(card).getByText("Pages (7)"));
        expect(await within(card).findByText("gep.com/software")).toBeInTheDocument();
    });

    it("sends each filter to the server", async () => {
        renderApp(<App />, { route: route(PROJECT_ID) });
        await screen.findByTestId("tracked-brands");
        expect(mockState.brandCalls.at(-1)).toEqual({
            period: "latest",
            from: null,
            to: null,
            engines: [],
            topic: null,
            names: null,
        });

        await choose("names-select", "Name no brand");
        await waitFor(() => expect(mockState.brandCalls.at(-1)?.names).toBe("none"));

        await choose("topic-select", "Pricing");
        await waitFor(() =>
            expect(mockState.brandCalls.at(-1)).toMatchObject({ names: "none", topic: "Pricing" }),
        );
    });

    it("says why when there is nothing to compare", async () => {
        renderApp(<App />, { route: route(PROJECT_2_ID) });

        expect(
            await screen.findByText(
                "No stored answer to compare in this period with these filters.",
            ),
        ).toBeInTheDocument();
        expect(
            within(screen.getByTestId("notes")).getByText(/No stored answer matches/),
        ).toBeInTheDocument();
        expect(screen.queryByTestId("tracked-brands")).toBeNull();
    });
});
