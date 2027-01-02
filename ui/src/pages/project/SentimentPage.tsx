/**
 * Sentiment: how the stored answers describe the brand and its rivals, in one
 * place (ADR 0044). Positive and negative are two figures with their counts,
 * never one score, and a brand nobody has scored says so.
 */
import { Alert, Empty, Skeleton, Space, Typography } from "antd";
import { useOutletContext } from "react-router-dom";
import type { Project } from "@/api/endpoints";
import { useBrandSentiment } from "@/api/queries";
import { ExportButton, ExportPage } from "@/components/export";
import { brandBlocks } from "@/lib/exports/sentiment";
import { BrandThemesSection } from "./brands/BrandThemes";
import { BrandTrends } from "./brands/BrandTrendCharts";
import { ScopeBar, ScopeNotes, scopeFacts, useScopeFilters } from "./brands/ScopeBar";
import { SentimentCharts } from "./sentiment/SentimentCharts";
import {
    Headline,
    Phrases,
    PlatformTiles,
    Sentences,
    SentimentSources,
} from "./sentiment/SentimentTables";

export function SentimentPage() {
    const { project } = useOutletContext<{ project: Project }>();
    const state = useScopeFilters();
    const { filters } = state;
    const { data: view, isLoading, error } = useBrandSentiment(project.id, filters);

    if (isLoading) return <Skeleton active paragraph={{ rows: 8 }} />;
    if (error || !view) {
        return (
            <Alert
                type="error"
                showIcon
                message={
                    error instanceof Error ? error.message : "The sentiment could not be read."
                }
            />
        );
    }
    const { scope } = view;
    const scored = view.total_sentences > 0;
    return (
        <ExportPage
            title="Sentiment"
            subtitle={project.name}
            projectId={project.id}
            scope={scopeFacts(scope, filters)}
            notes={view.notes}
        >
            <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <ScopeBar project={project} scope={scope} state={state} />
                <ScopeNotes
                    notes={view.notes}
                    empty={scope.answers === 0 ? "Nothing to read" : null}
                />
                {scored ? (
                    <>
                        <Space
                            style={{ width: "100%", justifyContent: "space-between" }}
                            align="baseline"
                        >
                            <Typography.Text strong>
                                How the answers describe {scope.brand}
                            </Typography.Text>
                            <ExportButton
                                title="Every tracked brand"
                                blocks={() => brandBlocks(view)}
                            />
                        </Space>
                        <Headline view={view} />
                        <SentimentCharts view={view} />
                        <PlatformTiles view={view} />
                        <BrandTrends
                            projectId={project.id}
                            filters={filters}
                            pageEmpty={false}
                            view="sentiment"
                        />
                        <BrandThemesSection projectId={project.id} filters={filters} />
                        <Phrases view={view} />
                        <SentimentSources view={view} />
                        <Sentences view={view} />
                    </>
                ) : (
                    <>
                        <Empty
                            description={
                                scope.answers === 0
                                    ? "No stored answer in this period with these filters."
                                    : "No sentence has been scored in this scope. Scoring runs after each crawl when it is switched on for the project; an owner can score stored answers with a paid pass."
                            }
                        />
                        <BrandTrends
                            projectId={project.id}
                            filters={filters}
                            pageEmpty
                            view="sentiment"
                        />
                    </>
                )}
            </Space>
        </ExportPage>
    );
}
