import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import { PROJECT_ID, mockState } from "@/mocks/handlers";

const FIRST = "What are the main capabilities of enterprise spend analysis tools?";

async function openPrompts() {
    const utils = renderApp(<App />, { route: `/projects/${PROJECT_ID}/prompts` });
    await screen.findByText(FIRST);
    return utils;
}
const rowOf = (text: string) => screen.getByText(text).closest("tr") as HTMLElement;

describe("prompts page", () => {
    it("lists prompts with verdict, volume and due state", async () => {
        await openPrompts();
        expect(screen.getByText(/Tracked prompts \(15\)/)).toBeInTheDocument();
        expect(screen.getAllByText("Linked").length).toBeGreaterThan(0);
        expect(screen.getAllByText("Absent").length).toBeGreaterThan(0);
    });

    it("stars a prompt optimistically and persists it", async () => {
        const user = userEvent.setup();
        await openPrompts();
        const row = rowOf(FIRST);
        await user.click(within(row).getByLabelText("Star"));
        expect(await within(row).findByLabelText("Unstar")).toBeInTheDocument();
        await waitFor(() =>
            expect(
                mockState.prompts[PROJECT_ID]?.find((p) => p.prompt_text === FIRST)?.important,
            ).toBe(true),
        );
    });

    it("imports pasted prompts and shows them", async () => {
        const user = userEvent.setup();
        await openPrompts();
        fireEvent.change(screen.getByLabelText("Prompts to import"), {
            target: {
                value: "Which S2P suite fits a mid-market manufacturer? | s2p suite | Selection\nno",
            },
        });
        await user.click(screen.getByText(/Import 1 prompt/));
        expect(
            await screen.findByText("Which S2P suite fits a mid-market manufacturer?"),
        ).toBeInTheDocument();
        expect(screen.getByText(/Tracked prompts \(16\)/)).toBeInTheDocument();
    });

    it("sends a spreadsheet to the server and shows the parse before importing", async () => {
        // A .xlsx cannot be read in the browser, and a wrong parse that reaches
        // the store has already minted ids that are never recomputed (ADR 0016),
        // so the file must land in the box for checking first.
        const user = userEvent.setup();
        await openPrompts();
        const before = mockState.prompts[PROJECT_ID]?.length ?? 0;

        const file = new File(
            ["Which S2P suite fits a mid-market manufacturer? | s2p suite | Selection"],
            "client-list.xlsx",
            { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
        );
        const input = document.querySelector('input[type="file"]') as HTMLInputElement;
        await user.upload(input, file);

        const banner = await screen.findByText(/client-list\.xlsx/);
        expect(banner).toBeTruthy();
        expect(screen.getByText(/Nothing has been saved yet/)).toBeTruthy();
        expect(screen.getByLabelText("Prompts to import")).toHaveValue(
            "Which S2P suite fits a mid-market manufacturer? | s2p suite | Selection",
        );
        expect(mockState.prompts[PROJECT_ID]?.length).toBe(before);

        await user.click(screen.getByText(/Import 1 prompt/));
        expect(
            await screen.findByText("Which S2P suite fits a mid-market manufacturer?"),
        ).toBeInTheDocument();
    });

    it("says why a file could not be read instead of failing silently", async () => {
        const user = userEvent.setup();
        await openPrompts();
        const file = new File(["ab"], "empty.xlsx", { type: "application/vnd.ms-excel" });
        const input = document.querySelector('input[type="file"]') as HTMLInputElement;
        await user.upload(input, file);

        expect(await screen.findByText(/No prompts were found in that file/)).toBeTruthy();
        expect(screen.queryByText(/Nothing has been saved yet/)).toBeNull();
    });

    it("filters to starred prompts only", async () => {
        const user = userEvent.setup();
        const target = mockState.prompts[PROJECT_ID]?.[1];
        target!.important = true;
        await openPrompts();
        await user.click(screen.getByText("Starred"));
        await waitFor(() => expect(screen.queryByText(FIRST)).not.toBeInTheDocument());
        expect(screen.getByText(target!.prompt_text)).toBeInTheDocument();
    });

    it("deletes a prompt after confirmation", async () => {
        const user = userEvent.setup();
        await openPrompts();
        await user.click(within(rowOf(FIRST)).getByLabelText(`Delete ${FIRST}`));
        const pop = (await screen.findByText("Remove this prompt from the project?")).closest(
            ".ant-popconfirm",
        ) as HTMLElement;
        await user.click(within(pop).getByText("Delete"));
        await waitFor(() => expect(screen.queryByText(FIRST)).not.toBeInTheDocument());
        expect(mockState.prompts[PROJECT_ID]?.some((p) => p.prompt_text === FIRST)).toBe(false);
    });
});
