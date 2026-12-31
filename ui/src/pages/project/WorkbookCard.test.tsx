/**
 * The workbook dialog (ADR 0029).
 *
 * The behaviour worth pinning is the warning: someone pooling several captures
 * must be told, before they generate, that the rates will be computed across
 * all the answers rather than averaged per capture. A wrong selection here
 * produces a plausible number, not an error, so the dialog is the last place
 * it can be caught.
 */
import { http, HttpResponse } from "msw";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { renderApp } from "@/test/render";
import { App } from "@/App";
import { PROJECT_ID, makeWorkbookRecord, mockState } from "@/mocks/handlers";
import { server } from "@/mocks/server";

vi.mock("@/api/client", async (importOriginal) => {
    const actual = await importOriginal<typeof import("@/api/client")>();
    return { ...actual, downloadFile: vi.fn().mockResolvedValue(undefined) };
});

import { downloadFile } from "@/api/client";
const mockDownloadFile = vi.mocked(downloadFile);

async function openDialog() {
    const user = userEvent.setup();
    renderApp(<App />, { route: `/projects/${PROJECT_ID}/reports` });
    await user.click(await screen.findByRole("button", { name: /Download a workbook/ }));
    return { user, dialog: await screen.findByRole("dialog") };
}

/**
 * Pick one of the mode buttons.
 *
 * `user.click` cannot reach them: antd renders a `Radio.Button` as a styled
 * label wrapping an input that carries `pointer-events: none`, which
 * user-event refuses on principle. The label is what a person clicks.
 */
function chooseMode(dialog: HTMLElement, label: string) {
    fireEvent.click(within(dialog).getByText(label));
}

describe("data workbooks", () => {
    it("offers the three ways of choosing captures", async () => {
        const { dialog } = await openDialog();
        expect(within(dialog).getByRole("radio", { name: "Most recent" })).toBeInTheDocument();
        expect(
            within(dialog).getByRole("radio", { name: "A particular date" }),
        ).toBeInTheDocument();
        expect(within(dialog).getByRole("radio", { name: "Pick several" })).toBeInTheDocument();
    });

    it("says one capture is one capture, and names the date", async () => {
        const { dialog } = await openDialog();
        expect(await within(dialog).findByText(/One capture/)).toBeInTheDocument();
        expect(within(dialog).getByText(/wide range/)).toBeInTheDocument();
    });

    it("warns that pooled rates are per answer, not an average of the captures", async () => {
        const { user, dialog } = await openDialog();
        chooseMode(dialog, "Pick several");

        const boxes = await within(dialog).findAllByRole("checkbox");
        // The header checkbox is first; tick two capture rows.
        const [, first, second] = boxes;
        expect(first).toBeDefined();
        expect(second).toBeDefined();
        await user.click(first!);
        await user.click(second!);

        expect(await within(dialog).findByText(/Pooling 2 captures/)).toBeInTheDocument();
        expect(within(dialog).getByText(/not the average of each capture/)).toBeInTheDocument();
    });

    it("will not generate with nothing selected", async () => {
        const { dialog } = await openDialog();
        chooseMode(dialog, "Pick several");
        expect(await within(dialog).findByText("Nothing selected yet")).toBeInTheDocument();
        expect(within(dialog).getByRole("button", { name: "Generate" })).toBeDisabled();
    });

    it("queues a workbook and lists it as an Excel download", async () => {
        const { user, dialog } = await openDialog();
        await user.click(within(dialog).getByRole("button", { name: "Generate" }));

        expect(await screen.findByText(/data workbook/)).toBeInTheDocument();
        await waitFor(() => expect(screen.getByText("done")).toBeInTheDocument());
        expect(screen.getByRole("button", { name: /Excel/ })).toBeEnabled();
        expect(mockState.reports[PROJECT_ID]?.[0]?.kind).toBe("workbook");
    });

    it("shows the row count and how many rows carry a note", async () => {
        // The note count is the first thing an analyst needs: it is how much of
        // the sheet needs reading rather than quoting.
        const { user, dialog } = await openDialog();
        await user.click(within(dialog).getByRole("button", { name: "Generate" }));
        expect(await screen.findByText(/300 rows/)).toBeInTheDocument();
        expect(screen.getByText(/38 with a note/)).toBeInTheDocument();
    });
});

describe("sheets and formats", () => {
    it("includes the summary and the gap analysis unless they are turned off", async () => {
        const { user, dialog } = await openDialog();
        const summary = within(dialog).getByRole("checkbox", { name: /Summary/ });
        const gaps = within(dialog).getByRole("checkbox", { name: /Gap analysis/ });
        expect(summary).toBeChecked();
        expect(gaps).toBeChecked();

        await user.click(gaps);
        await user.click(within(dialog).getByRole("button", { name: "Generate" }));

        await waitFor(() => expect(mockState.reports[PROJECT_ID]?.[0]).toBeDefined());
        const queued = mockState.reports[PROJECT_ID]![0]!.workbook!;
        expect(queued.include_summary).toBe(true);
        expect(queued.include_gap_analysis).toBe(false);
    });

    it("always asks for Excel, even when another format is ticked", async () => {
        // Excel is the workbook itself: the others are extracts of it, so a
        // request for CSV alone would leave the sheets with nowhere to go.
        const { user, dialog } = await openDialog();
        await user.click(within(dialog).getByRole("checkbox", { name: /CSV/ }));
        await user.click(within(dialog).getByRole("button", { name: "Generate" }));

        await waitFor(() => expect(mockState.reports[PROJECT_ID]?.[0]).toBeDefined());
        expect(mockState.reports[PROJECT_ID]![0]!.workbook!.formats).toEqual(["xlsx", "csv"]);
    });

    it("offers a download link per format the workbook was asked for", async () => {
        mockDownloadFile.mockClear();
        const { user, dialog } = await openDialog();
        await user.click(within(dialog).getByRole("checkbox", { name: /JSON/ }));
        await user.click(within(dialog).getByRole("button", { name: "Generate" }));

        await waitFor(() => expect(screen.getByText("done")).toBeInTheDocument());
        expect(screen.getByRole("button", { name: /Excel/ })).toBeInTheDocument();
        const jsonBtn = screen.getByRole("button", { name: "JSON" });
        expect(jsonBtn).toBeInTheDocument();
        await user.click(jsonBtn);
        expect(mockDownloadFile).toHaveBeenCalledWith(expect.stringContaining("format=json"));
        // Never offered: it was not asked for, and the server would refuse it.
        expect(screen.queryByRole("button", { name: "CSV" })).not.toBeInTheDocument();
    });
});

describe("progress", () => {
    it("shows how far a build has got instead of a bare state tag", async () => {
        // "running" for ninety seconds tells an analyst nothing about whether
        // the build is nearly done or stuck.
        // The row as the poll returns it mid-build, installed before the first
        // fetch: once a list has settled the query stops refetching.
        server.use(
            http.get(`/api/projects/${PROJECT_ID}/reports`, () =>
                HttpResponse.json([
                    {
                        ...makeWorkbookRecord(PROJECT_ID, {
                            market: "Canada",
                            include_summary: true,
                            include_gap_analysis: true,
                            include_sentiment: true,
                            collapse_identical: true,
                        }),
                        state: "running",
                        percent: 55,
                        step: "Building the gap analysis",
                        file_name: null,
                        finished_at: null,
                    },
                ]),
            ),
        );
        renderApp(<App />, { route: `/projects/${PROJECT_ID}/reports` });
        expect(await screen.findByText("Building the gap analysis")).toBeInTheDocument();
        expect(screen.getByLabelText("55% complete")).toBeInTheDocument();
        expect(screen.queryByText("running")).not.toBeInTheDocument();
    });
});
