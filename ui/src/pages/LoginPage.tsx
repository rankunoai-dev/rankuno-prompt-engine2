/** Client login page (c-deliverable). Shown when client auth is active and no token is stored. */
import { useState } from "react";
import { Button, Card, Form, Input, Typography, Alert, Space } from "antd";
import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { useAuthStore, type ClientRole } from "@/store/auth";

const { Title, Text } = Typography;

interface LoginForm {
    username: string;
    password: string;
}

export function LoginPage() {
    const login = useAuthStore((s) => s.login);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    async function onFinish(values: LoginForm) {
        setLoading(true);
        setError(null);
        try {
            const res = await fetch("/api/auth/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(values),
            });
            if (!res.ok) {
                const data = (await res.json().catch(() => null)) as {
                    detail?: unknown;
                } | null;
                const detail = data?.detail;
                setError(typeof detail === "string" ? detail : "Login failed");
                return;
            }
            const data = (await res.json()) as {
                token: string;
                user: {
                    id: string;
                    username: string;
                    display_name: string;
                    role: ClientRole;
                    project_ids: string[];
                };
                expires_at: string;
            };
            login(data.token, data.user, data.expires_at);
        } catch {
            setError("Could not reach the server.");
        } finally {
            setLoading(false);
        }
    }

    return (
        <div
            style={{
                display: "flex",
                justifyContent: "center",
                alignItems: "center",
                minHeight: "100vh",
                background: "var(--ant-color-bg-layout)",
            }}
        >
            <Card style={{ width: 380, boxShadow: "0 2px 12px rgba(0,0,0,.12)" }}>
                <Space direction="vertical" size="middle" style={{ width: "100%" }}>
                    <div style={{ textAlign: "center" }}>
                        <Title level={3} style={{ marginBottom: 4 }}>
                            Prompt Engine
                        </Title>
                        <Text type="secondary">Sign in to your account</Text>
                    </div>
                    {error && (
                        <Alert
                            message={error}
                            type="error"
                            showIcon
                            closable
                            onClose={() => setError(null)}
                        />
                    )}
                    <Form<LoginForm> onFinish={onFinish} layout="vertical" requiredMark={false}>
                        <Form.Item
                            name="username"
                            rules={[{ required: true, message: "Enter your username" }]}
                        >
                            <Input
                                prefix={<UserOutlined />}
                                placeholder="Username"
                                aria-label="Username"
                                autoComplete="username"
                                size="large"
                                autoFocus
                            />
                        </Form.Item>
                        <Form.Item
                            name="password"
                            rules={[{ required: true, message: "Enter your password" }]}
                        >
                            <Input.Password
                                prefix={<LockOutlined />}
                                placeholder="Password"
                                aria-label="Password"
                                autoComplete="current-password"
                                size="large"
                            />
                        </Form.Item>
                        <Form.Item style={{ marginBottom: 0 }}>
                            <Button
                                type="primary"
                                htmlType="submit"
                                block
                                size="large"
                                loading={loading}
                            >
                                Sign in
                            </Button>
                        </Form.Item>
                    </Form>
                </Space>
            </Card>
        </div>
    );
}
