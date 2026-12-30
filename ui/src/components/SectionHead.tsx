/** A named row over a group of tiles, with the group's own controls at its end. */
import type { ReactNode } from "react";
import { Typography } from "antd";

export function SectionHead({ title, children }: { title: string; children?: ReactNode }) {
    return (
        <div className="pe-section-head">
            <Typography.Text strong>{title}</Typography.Text>
            {children}
        </div>
    );
}
