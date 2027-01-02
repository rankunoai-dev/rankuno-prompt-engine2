import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { renderApp } from "@/test/render";
import { AuthGate } from "./AuthGate";
import { useAuthStore } from "@/store/auth";
import { server } from "@/mocks/server";
import { runSeries } from "@/lib/activityCharts";
import type { RunRow } from "@/api/endpoints";

const INITIAL_AUTH = useAuthStore.getInitialState();

describe("AuthGate", () => {
    beforeEach(() => {
        useAuthStore.setState(INITIAL_AUTH, true);
    });
    it("passes children through when /me returns 404 (auth not active)", async () => {
        // Default handler already returns 404 for /api/auth/me
        renderApp(
            <AuthGate>
                <div>child content</div>
            </AuthGate>,
        );
        await waitFor(() => expect(screen.getByText("child content")).toBeInTheDocument());
    });

    it("shows login page when /me returns 401 and no token is set", async () => {
        server.use(http.get("/api/auth/me", () => new HttpResponse(null, { status: 401 })));
        renderApp(
            <AuthGate>
                <div>child content</div>
            </AuthGate>,
        );
        await waitFor(() =>
            expect(screen.getByText("Sign in to your account")).toBeInTheDocument(),
        );
        expect(screen.queryByText("child content")).not.toBeInTheDocument();
    });

    it("shows retry when /me returns 503 and a token is set", async () => {
        server.use(http.get("/api/auth/me", () => new HttpResponse(null, { status: 503 })));
        useAuthStore.setState({
            token: "test-token",
            checked: false,
            authEnabled: true,
        });
        renderApp(
            <AuthGate>
                <div>child content</div>
            </AuthGate>,
        );
        await waitFor(() =>
            expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument(),
        );
        expect(screen.queryByText("child content")).not.toBeInTheDocument();
    });
});

describe("runSeries with null costs", () => {
    it("returns null cost and running when estimated_cost_usd is null", () => {
        const runs: RunRow[] = [
            {
                run_id: "r1",
                started_at: "2026-01-01T00:00:00Z",
                finished_at: "2026-01-01T01:00:00Z",
                engine_calls: 10,
                failed_engine_calls: 1,
                estimated_cost_usd: null,
                prompts_selected: 5,
                report_path: null,
            },
            {
                run_id: "r2",
                started_at: "2026-01-02T00:00:00Z",
                finished_at: "2026-01-02T01:00:00Z",
                engine_calls: 20,
                failed_engine_calls: 2,
                estimated_cost_usd: null,
                prompts_selected: 10,
                report_path: null,
            },
        ];
        const points = runSeries(runs);
        expect(points).toHaveLength(2);
        expect(points[0]!.cost).toBeNull();
        expect(points[0]!.running).toBeNull();
        expect(points[1]!.cost).toBeNull();
        expect(points[1]!.running).toBeNull();
    });

    it("turns running null once any cost is null", () => {
        const runs: RunRow[] = [
            {
                run_id: "r1",
                started_at: "2026-01-01T00:00:00Z",
                finished_at: "2026-01-01T01:00:00Z",
                engine_calls: 10,
                failed_engine_calls: 0,
                estimated_cost_usd: 0.5,
                prompts_selected: 5,
                report_path: null,
            },
            {
                run_id: "r2",
                started_at: "2026-01-02T00:00:00Z",
                finished_at: "2026-01-02T01:00:00Z",
                engine_calls: 20,
                failed_engine_calls: 0,
                estimated_cost_usd: null,
                prompts_selected: 10,
                report_path: null,
            },
        ];
        const points = runSeries(runs);
        expect(points[0]!.cost).toBe(0.5);
        expect(points[0]!.running).toBe(0.5);
        expect(points[1]!.cost).toBeNull();
        expect(points[1]!.running).toBeNull();
    });
});
