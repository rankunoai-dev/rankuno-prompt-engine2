"""Tests for client auth: user CRUD, login/logout, project isolation, middleware."""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.modules.control_plane.app import create_app
from src.modules.control_plane.client_auth import ClientRole, ClientUserCreate, UserStore
from src.modules.control_plane.jobs import JobManager
from src.modules.control_plane.runner import ProjectRunner
from src.modules.control_plane.schemas import ProjectCreate, ProjectRunRecord, SamplingSummary
from src.modules.prompt_tracking.schemas import TrackerRunSummary
from tests.modules.control_plane.conftest import CLIENT, NOW
from tests.modules.control_plane.test_runner import FakePipeline

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def users(tmp_path) -> UserStore:
    return UserStore(tmp_path / "cp.sqlite")


def _make_app(store, db, settings, *, client_auth: bool = False):
    """Build a TestClient optionally with client auth turned on."""
    settings = settings.model_copy(update={"client_auth_enabled": client_auth})
    fake = FakePipeline(db=db)
    runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
    jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
    return TestClient(create_app(store, db, runner, jobs, settings=lambda: settings))


def _create_project(tc, **overrides):
    body = {"name": "Test project", "client": CLIENT, **overrides}
    res = tc.post("/api/projects", json=body)
    assert res.status_code == 201, res.text
    return res.json()


# ---------------------------------------------------------------------------
# UserStore unit tests
# ---------------------------------------------------------------------------


class TestUserStore:
    def test_create_and_get(self, users):
        body = ClientUserCreate(
            username="alice", password="secret123pass", display_name="Alice", role=ClientRole.CLIENT
        )
        user = users.create_user(body)
        assert user.username == "alice"
        assert user.display_name == "Alice"
        assert user.role == ClientRole.CLIENT

        fetched = users.get_user(user.id)
        assert fetched.id == user.id

    def test_duplicate_username(self, users):
        body = ClientUserCreate(username="bob", password="secret123pass")
        users.create_user(body)
        with pytest.raises(ValueError, match="already taken"):
            users.create_user(body)

    def test_case_insensitive_lookup(self, users):
        users.create_user(ClientUserCreate(username="Carol", password="secret123pass"))
        assert users.get_user_by_username("carol") is not None
        assert users.get_user_by_username("CAROL") is not None

    def test_login_valid(self, users):
        users.create_user(
            ClientUserCreate(username="dave", password="mypassword12x", role=ClientRole.ANALYST)
        )
        resp = users.login("dave", "mypassword12x")
        assert resp is not None
        assert resp.user.username == "dave"
        assert len(resp.token) > 20

    def test_login_wrong_password(self, users):
        users.create_user(ClientUserCreate(username="eve", password="correct12pass"))
        assert users.login("eve", "wrong") is None

    def test_login_nonexistent_user(self, users):
        assert users.login("nobody", "pass") is None

    def test_validate_token(self, users):
        users.create_user(ClientUserCreate(username="frank", password="secret123pass"))
        resp = users.login("frank", "secret123pass")
        assert resp is not None
        validated = users.validate_token(resp.token)
        assert validated is not None
        assert validated.username == "frank"

    def test_validate_expired_or_invalid(self, users):
        assert users.validate_token("bogus-token") is None

    def test_logout_invalidates_token(self, users):
        users.create_user(ClientUserCreate(username="grace", password="secret123pass"))
        resp = users.login("grace", "secret123pass")
        assert resp is not None
        users.logout(resp.token)
        assert users.validate_token(resp.token) is None

    def test_delete_user_cascades_sessions(self, users):
        user = users.create_user(ClientUserCreate(username="heidi", password="secret123pass"))
        resp = users.login("heidi", "secret123pass")
        assert resp is not None
        users.delete_user(user.id)
        assert users.validate_token(resp.token) is None
        with pytest.raises(KeyError):
            users.get_user(user.id)

    def test_update_user(self, users):
        from src.modules.control_plane.client_auth import ClientUserUpdate

        user = users.create_user(
            ClientUserCreate(
                username="ivan",
                password="secret123pass",
                project_ids=["p1"],
                role=ClientRole.CLIENT,
            )
        )
        updated = users.update_user(
            user.id, ClientUserUpdate(display_name="Ivan K.", project_ids=["p1", "p2"])
        )
        assert updated.display_name == "Ivan K."
        assert updated.project_ids == ["p1", "p2"]

    def test_has_users(self, users):
        assert users.has_users() is False
        users.create_user(ClientUserCreate(username="judy", password="secret123pass"))
        assert users.has_users() is True


# ---------------------------------------------------------------------------
# HTTP route tests (client auth enabled)
# ---------------------------------------------------------------------------


class TestClientRoutes:
    @pytest.fixture
    def tc(self, store, db, settings):
        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        with TestClient(create_app(store, db, runner, jobs, settings=lambda: settings)) as c:
            yield c

    def test_login_no_users_returns_401(self, tc):
        resp = tc.post("/api/auth/login", json={"username": "x", "password": "y"})
        assert resp.status_code == 401

    def test_health_is_public(self, tc):
        resp = tc.get("/api/health")
        assert resp.status_code == 200

    def test_api_without_auth_returns_401(self, tc):
        resp = tc.get("/api/projects")
        assert resp.status_code == 401


class TestProjectIsolation:
    """Client users see only their assigned projects; analysts see all."""

    @pytest.fixture
    def tc_with_users(self, store, db, settings):
        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        # Create two projects
        p1 = store.create_project(ProjectCreate(name="Project A", client=CLIENT))
        p2 = store.create_project(ProjectCreate(name="Project B", client=CLIENT))

        # Create an analyst and a client user
        users.create_user(
            ClientUserCreate(username="analyst1", password="secret123pass", role=ClientRole.ANALYST)
        )
        users.create_user(
            ClientUserCreate(
                username="client1",
                password="secret123pass",
                role=ClientRole.CLIENT,
                project_ids=[p1.id],
            )
        )

        analyst_login = users.login("analyst1", "secret123pass")
        client_login = users.login("client1", "secret123pass")
        assert analyst_login is not None
        assert client_login is not None

        with TestClient(app) as tc:
            tc.p1_id = p1.id  # type: ignore[attr-defined]
            tc.p2_id = p2.id  # type: ignore[attr-defined]
            tc.analyst_token = analyst_login.token  # type: ignore[attr-defined]
            tc.client_token = client_login.token  # type: ignore[attr-defined]
            yield tc

    def test_analyst_sees_all_projects(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get("/api/projects", headers={"Authorization": f"Bearer {tc.analyst_token}"})
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()}
        assert tc.p1_id in ids
        assert tc.p2_id in ids

    def test_client_sees_only_assigned(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get("/api/projects", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()}
        assert tc.p1_id in ids
        assert tc.p2_id not in ids

    def test_client_cannot_access_unassigned_project(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get(
            f"/api/projects/{tc.p2_id}",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 404

    def test_client_can_access_assigned_project(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get(
            f"/api/projects/{tc.p1_id}",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["id"] == tc.p1_id

    def test_me_returns_current_user(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get("/api/auth/me", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 200
        assert resp.json()["username"] == "client1"
        assert resp.json()["role"] == "client"

    def test_logout_invalidates_token(self, tc_with_users):
        tc = tc_with_users
        resp = tc.post("/api/auth/logout", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 204
        resp2 = tc.get("/api/projects", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp2.status_code == 401

    def test_admin_routes_blocked_for_client(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get("/api/admin/users", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 403

    def test_admin_routes_blocked_for_analyst(self, tc_with_users):
        tc = tc_with_users
        resp = tc.get("/api/admin/users", headers={"Authorization": f"Bearer {tc.analyst_token}"})
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Middleware tests
# ---------------------------------------------------------------------------


class TestClientAuthMiddleware:
    """Tests for the middleware itself, without the route layer."""

    @pytest.fixture
    def tc(self, store, db, settings):
        """App with client auth and Basic auth both configured."""
        settings = settings.model_copy(
            update={
                "client_auth_enabled": True,
                "control_plane_user": "team",
                "control_plane_password": SecretStr("teampass"),
            }
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        with TestClient(create_app(store, db, runner, jobs, settings=lambda: settings)) as c:
            yield c

    def test_basic_auth_fallback_works(self, tc):
        resp = tc.get("/api/projects", auth=("team", "teampass"))
        assert resp.status_code == 200

    def test_basic_auth_wrong_password(self, tc):
        resp = tc.get("/api/projects", auth=("team", "wrong"))
        assert resp.status_code == 401

    def test_no_auth_on_api_returns_401(self, tc):
        resp = tc.get("/api/projects")
        assert resp.status_code == 401

    def test_invalid_bearer_returns_401(self, tc):
        resp = tc.get("/api/projects", headers={"Authorization": "Bearer garbage"})
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Master role + auth config + demo project tests
# ---------------------------------------------------------------------------


class TestMasterRoleAndDemoProject:
    """Master user sees everything; auth/config is public; demo project endpoint."""

    @pytest.fixture
    def tc_all(self, store, db, settings):
        demo_proj = store.create_project(ProjectCreate(name="Demo project", client=CLIENT))

        settings = settings.model_copy(
            update={
                "client_auth_enabled": True,
                "control_plane_user": None,
                "demo_project_id": demo_proj.id,
            }
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        p_other = store.create_project(ProjectCreate(name="Other project", client=CLIENT))

        m_user = users.create_user(
            ClientUserCreate(username="boss", password="secret123pass", role=ClientRole.MASTER)
        )
        a_user = users.create_user(
            ClientUserCreate(username="analyst2", password="secret123pass", role=ClientRole.ANALYST)
        )
        c_user = users.create_user(
            ClientUserCreate(
                username="client2",
                password="secret123pass",
                role=ClientRole.CLIENT,
                project_ids=[p_other.id],
            )
        )

        m_login = users.login("boss", "secret123pass")
        a_login = users.login("analyst2", "secret123pass")
        c_login = users.login("client2", "secret123pass")
        assert m_login and a_login and c_login

        # Seed a run row so cost-hiding tests iterate at least once.
        from datetime import timedelta

        db.record_run(
            TrackerRunSummary(
                run_id="run_seed_0001",
                lob=CLIENT["lob"],
                brand_name=CLIENT["brand_name"],
                started_at=NOW - timedelta(hours=1),
                finished_at=NOW,
                candidates_generated=0,
                candidates_kept=0,
                prompts_selected=5,
                engine_calls=10,
                failed_engine_calls=0,
                estimated_cost_usd=0.42,
                semrush_units=0,
                report_path="/reports/test.pdf",
            )
        )

        # Seed a crawl with sampling so the crawls cost-hiding test iterates.
        runner._positions.record_project_run(
            ProjectRunRecord(
                id="crawl_seed_01",
                project_id=p_other.id,
                started_at=NOW - timedelta(hours=1),
                finished_at=NOW,
                run_ids=["run_seed_0001"],
                prompts_run=5,
                batches=1,
                statuses=["SUCCESS"],
                full=True,
                sampling=SamplingSummary(
                    policy="fixed",
                    pairs=10,
                    due_pairs=5,
                    stretched_pairs=2,
                    skipped_pairs=3,
                    boosted_pairs=0,
                    calls_planned=7,
                    calls_baseline=10,
                    calls_saved=3,
                    calls_boosted=0,
                    est_cost_planned_usd=0.18,
                    est_cost_baseline_usd=0.25,
                ),
            )
        )

        with TestClient(app) as tc:
            tc.demo_id = demo_proj.id  # type: ignore[attr-defined]
            tc.other_id = p_other.id  # type: ignore[attr-defined]
            tc.master_token = m_login.token  # type: ignore[attr-defined]
            tc.analyst_token = a_login.token  # type: ignore[attr-defined]
            tc.client_token = c_login.token  # type: ignore[attr-defined]
            tc.master_user_id = m_user.id  # type: ignore[attr-defined]
            tc.analyst_user_id = a_user.id  # type: ignore[attr-defined]
            tc.client_user_id = c_user.id  # type: ignore[attr-defined]
            yield tc

    # -- auth/config requires auth and returns demo_project_id --

    def test_auth_config_requires_auth(self, tc_all):
        resp = tc_all.get("/api/auth/config")
        assert resp.status_code == 401

    def test_auth_config_with_token(self, tc_all):
        tc = tc_all
        resp = tc.get(
            "/api/auth/config",
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["client_auth_enabled"] is True
        assert body["has_demo_project"] is True

    # -- auth/me includes has_demo_project --

    def test_me_includes_demo_project(self, tc_all):
        tc = tc_all
        resp = tc.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_demo_project"] is True

    # -- master sees all projects --

    def test_master_sees_all_projects(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/projects", headers={"Authorization": f"Bearer {tc.master_token}"})
        assert resp.status_code == 200
        ids = {p["id"] for p in resp.json()}
        assert tc.demo_id in ids
        assert tc.other_id in ids

    # -- master can access admin routes --

    def test_master_can_list_users(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/admin/users", headers={"Authorization": f"Bearer {tc.master_token}"})
        assert resp.status_code == 200
        assert len(resp.json()) == 3

    def test_master_can_create_user(self, tc_all):
        tc = tc_all
        resp = tc.post(
            "/api/admin/users",
            json={"username": "newguy", "password": "secret123pass"},
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 201
        assert resp.json()["username"] == "newguy"

    # -- client cannot access admin routes --

    def test_client_blocked_from_admin(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/admin/users", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 403

    # -- demo project endpoint --

    def test_demo_project_blocked_for_client(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/demo/project", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 403

    def test_demo_project_unauthenticated_returns_401(self, tc_all):
        resp = tc_all.get("/api/demo/project")
        assert resp.status_code == 401

    def test_demo_project_master_can_access(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/demo/project", headers={"Authorization": f"Bearer {tc.master_token}"})
        assert resp.status_code == 200
        assert resp.json()["id"] == tc.demo_id

    def test_me_returns_master_role(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/auth/me", headers={"Authorization": f"Bearer {tc.master_token}"})
        assert resp.status_code == 200
        assert resp.json()["role"] == "master"

    # -- project isolation on sub-routes --

    def test_client_blocked_from_unassigned_prompts(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.demo_id}/prompts",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 404

    def test_client_blocked_from_unassigned_insights(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.demo_id}/insights",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 404

    def test_client_can_reach_assigned_prompts(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.other_id}/prompts",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 200

    def test_client_blocked_from_unassigned_results(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.demo_id}/results",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 404

    def test_client_blocked_from_unassigned_runs(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.demo_id}/runs",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 404

    def test_master_reaches_any_sub_route(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.demo_id}/prompts",
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 200

    def test_costs_blocked_for_client(self, tc_all):
        tc = tc_all
        resp = tc.get("/api/costs", headers={"Authorization": f"Bearer {tc.client_token}"})
        assert resp.status_code == 403

    def test_costs_blocked_for_client_with_project(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/costs?project_id={tc.other_id}",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    # -- client is read-only: mutating routes return 403 --

    def test_client_cannot_create_project(self, tc_all):
        tc = tc_all
        resp = tc.post(
            "/api/projects",
            json={"name": "Rogue project", "client": CLIENT},
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    def test_client_cannot_delete_project(self, tc_all):
        tc = tc_all
        resp = tc.delete(
            f"/api/projects/{tc.other_id}",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    def test_client_cannot_run(self, tc_all):
        tc = tc_all
        resp = tc.post(
            f"/api/projects/{tc.other_id}/run",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    # -- unauthenticated access to data-bearing docs returns 401 --

    def test_atlas_data_unauthenticated_returns_401(self, tc_all):
        resp = tc_all.get("/docs/prompt-atlas-data.json")
        assert resp.status_code == 401

    def test_openapi_json_unauthenticated_returns_401(self, tc_all):
        resp = tc_all.get("/openapi.json")
        assert resp.status_code == 401

    # -- client blocked from credentials route --

    def test_client_cannot_set_credentials(self, tc_all):
        tc = tc_all
        resp = tc.put(
            f"/api/projects/{tc.other_id}/credentials",
            json={"owner": "hacker", "password": "pwned1234567"},
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    # -- client blocked from atlas data --

    def test_client_blocked_from_atlas_data(self, tc_all):
        tc = tc_all
        resp = tc.get(
            "/docs/prompt-atlas-data.json",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 403

    # -- login throttling --

    def test_login_throttle_returns_429(self, tc_all):
        tc = tc_all
        for _ in range(5):
            tc.post(
                "/api/auth/login",
                json={"username": "boss", "password": "wrongpassword1"},
            )
        resp = tc.post(
            "/api/auth/login",
            json={"username": "boss", "password": "wrongpassword1"},
        )
        assert resp.status_code == 429
        assert "Retry-After" in resp.headers

    # -- session invalidated on role change --

    def test_session_invalidated_on_role_change(self, tc_all):
        tc = tc_all
        resp = tc.put(
            f"/api/admin/users/{tc.client_user_id}",
            json={"role": "analyst"},
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 200
        resp = tc.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 401

    # -- session invalidated on password change --

    def test_session_invalidated_on_password_change(self, tc_all):
        tc = tc_all
        resp = tc.put(
            f"/api/admin/users/{tc.analyst_user_id}",
            json={"password": "newpassword12x"},
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 200
        resp = tc.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {tc.analyst_token}"},
        )
        assert resp.status_code == 401

    # -- analyst blocked from admin routes (master-only) --

    def test_analyst_cannot_create_user(self, tc_all):
        tc = tc_all
        resp = tc.post(
            "/api/admin/users",
            json={"username": "sneaky", "password": "secret123pass"},
            headers={"Authorization": f"Bearer {tc.analyst_token}"},
        )
        assert resp.status_code == 403

    # -- last-master protection --

    def test_cannot_demote_last_master(self, tc_all):
        tc = tc_all
        resp = tc.put(
            f"/api/admin/users/{tc.master_user_id}",
            json={"role": "analyst"},
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 400
        assert "last master" in resp.json()["detail"].lower()

    def test_cannot_delete_last_master(self, tc_all):
        tc = tc_all
        resp = tc.delete(
            f"/api/admin/users/{tc.master_user_id}",
            headers={"Authorization": f"Bearer {tc.master_token}"},
        )
        assert resp.status_code == 400
        assert "last master" in resp.json()["detail"].lower()

    # -- client runs route strips cost/path --

    def test_client_runs_hide_cost_and_path(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.other_id}/runs",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) > 0
        for row in rows:
            assert row.get("estimated_cost_usd") is None
            assert row.get("report_path") is None

    # -- client crawls route strips sampling costs --

    def test_client_crawls_hide_sampling_costs(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.other_id}/crawls",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 200
        rows = resp.json()
        assert len(rows) > 0
        for rec in rows:
            sampling = rec.get("sampling")
            if sampling is not None:
                assert sampling.get("est_cost_planned_usd") is None
                assert sampling.get("est_cost_baseline_usd") is None

    # -- /sampling route strips cost fields for CLIENT --

    def test_client_sampling_hides_costs(self, tc_all):
        tc = tc_all
        resp = tc.get(
            f"/api/projects/{tc.other_id}/sampling",
            headers={"Authorization": f"Bearer {tc.client_token}"},
        )
        assert resp.status_code == 200
        summary = resp.json()["summary"]
        assert summary["est_cost_planned_usd"] is None
        assert summary["est_cost_baseline_usd"] is None

    # -- login throttle normalises username case --

    def test_throttle_normalises_username_case(self, tc_all):
        tc = tc_all
        # Exhaust the per-user budget using mixed case
        for variant in ["Boss", "BOSS", "bOss", "boSS", "boss"]:
            tc.post("/api/auth/login", json={"username": variant, "password": "wrongpass12xx"})
        resp = tc.post(
            "/api/auth/login",
            json={"username": "boss", "password": "wrongpass12xx"},
        )
        assert resp.status_code == 429


# ---------------------------------------------------------------------------
# Bootstrap master seeding
# ---------------------------------------------------------------------------


class TestBootstrapMaster:
    def test_bootstrap_creates_admin_user(self, store, db, settings):
        settings = settings.model_copy(
            update={
                "client_auth_enabled": True,
                "control_plane_user": None,
                "client_bootstrap_password": SecretStr("bootstrap12pass"),
            }
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        with TestClient(create_app(store, db, runner, jobs, settings=lambda: settings)):
            users = UserStore(settings.tracker_db_path)
            assert users.has_users() is True
            admin = users.get_user_by_username("admin")
            assert admin is not None
            assert admin.role == ClientRole.MASTER

    def test_bootstrap_short_password_does_not_seed(self, store, db, settings):
        settings = settings.model_copy(
            update={
                "client_auth_enabled": True,
                "control_plane_user": None,
                "client_bootstrap_password": SecretStr("short"),
            }
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        with TestClient(create_app(store, db, runner, jobs, settings=lambda: settings)):
            users = UserStore(settings.tracker_db_path)
            assert users.has_users() is False


# ---------------------------------------------------------------------------
# Jobs isolation for CLIENT users
# ---------------------------------------------------------------------------


class TestJobsIsolation:
    """CLIENT users see only jobs for their assigned projects."""

    @pytest.fixture
    def tc_jobs(self, store, db, settings):
        p1 = store.create_project(ProjectCreate(name="Project A", client=CLIENT))
        p2 = store.create_project(ProjectCreate(name="Project B", client=CLIENT))

        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        users.create_user(
            ClientUserCreate(
                username="master_j",
                password="secret123pass",
                role=ClientRole.MASTER,
            )
        )
        users.create_user(
            ClientUserCreate(
                username="client_a",
                password="secret123pass",
                role=ClientRole.CLIENT,
                project_ids=[p1.id],
            )
        )
        m_login = users.login("master_j", "secret123pass")
        c_login = users.login("client_a", "secret123pass")
        assert m_login and c_login

        # Submit one job per project so filtering tests iterate.
        j1 = jobs.submit(p1.id)
        j2 = jobs.submit(p2.id)

        with TestClient(app) as tc:
            tc.p1_id = p1.id  # type: ignore[attr-defined]
            tc.p2_id = p2.id  # type: ignore[attr-defined]
            tc.token = c_login.token  # type: ignore[attr-defined]
            tc.master_token = m_login.token  # type: ignore[attr-defined]
            tc.j1_id = j1.id  # type: ignore[attr-defined]
            tc.j2_id = j2.id  # type: ignore[attr-defined]
            yield tc

    def test_all_jobs_filtered_for_client(self, tc_jobs):
        tc = tc_jobs
        resp = tc.get("/api/jobs", headers={"Authorization": f"Bearer {tc.token}"})
        assert resp.status_code == 200
        jobs_list = resp.json()
        assert len(jobs_list) > 0
        for job in jobs_list:
            assert job["project_id"] == tc.p1_id

    def test_single_job_blocked_for_unassigned(self, tc_jobs):
        tc = tc_jobs
        resp = tc.get(
            f"/api/jobs/{tc.j2_id}",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 404

    def test_single_job_allowed_for_assigned(self, tc_jobs):
        tc = tc_jobs
        resp = tc.get(
            f"/api/jobs/{tc.j1_id}",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 200
        assert resp.json()["project_id"] == tc.p1_id

    def test_project_jobs_blocked_for_unassigned(self, tc_jobs):
        tc = tc_jobs
        resp = tc.get(
            f"/api/projects/{tc.p2_id}/jobs",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Export isolation for CLIENT users
# ---------------------------------------------------------------------------


class TestExportIsolation:
    """CLIENT cannot export data from an unassigned project."""

    @pytest.fixture
    def tc_export(self, store, db, settings):
        p1 = store.create_project(ProjectCreate(name="Project A", client=CLIENT))
        p2 = store.create_project(ProjectCreate(name="Project B", client=CLIENT))

        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        users.create_user(
            ClientUserCreate(
                username="client_b",
                password="secret123pass",
                role=ClientRole.CLIENT,
                project_ids=[p1.id],
            )
        )
        login = users.login("client_b", "secret123pass")
        assert login is not None

        with TestClient(app) as tc:
            tc.p1_id = p1.id  # type: ignore[attr-defined]
            tc.p2_id = p2.id  # type: ignore[attr-defined]
            tc.token = login.token  # type: ignore[attr-defined]
            yield tc

    def test_export_assigned_project_ok(self, tc_export):
        tc = tc_export
        resp = tc.get(
            f"/api/projects/{tc.p1_id}/export",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 200

    def test_export_unassigned_project_blocked(self, tc_export):
        tc = tc_export
        resp = tc.get(
            f"/api/projects/{tc.p2_id}/export",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Session expiry
# ---------------------------------------------------------------------------


class TestSessionExpiry:
    """An expired session token is rejected."""

    def test_expired_token_returns_401(self, store, db, settings):
        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        users.create_user(
            ClientUserCreate(
                username="expiry_user", password="secret123pass", role=ClientRole.ANALYST
            )
        )
        login = users.login("expiry_user", "secret123pass")
        assert login is not None

        conn = sqlite3.connect(str(settings.tracker_db_path))
        conn.execute("UPDATE client_sessions SET expires_at = '2020-01-01T00:00:00+00:00'")
        conn.commit()
        conn.close()

        with TestClient(app) as tc:
            resp = tc.get("/api/projects", headers={"Authorization": f"Bearer {login.token}"})
            assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Parametrized route isolation — every project-scoped GET blocks unassigned
# ---------------------------------------------------------------------------

_ISOLATED_SUFFIXES = [
    "reports",
    "alerts",
    "alerts/history",
    "crawler-logs",
    "visibility",
    "sampling",
    "access",
    "runs",
    "prompts",
    "insights",
    "results",
]


class TestRouteIsolation:
    """A CLIENT user gets 404 on every project-scoped route for an unassigned project."""

    @pytest.fixture
    def tc_iso(self, store, db, settings):
        p1 = store.create_project(ProjectCreate(name="Assigned", client=CLIENT))
        p2 = store.create_project(ProjectCreate(name="Unassigned", client=CLIENT))

        settings = settings.model_copy(
            update={"client_auth_enabled": True, "control_plane_user": None}
        )
        fake = FakePipeline(db=db)
        runner = ProjectRunner(store, db, settings=settings, pipeline=fake, clock=lambda: NOW)
        jobs = JobManager(runner, store, autostart=False, clock=lambda: NOW)
        app = create_app(store, db, runner, jobs, settings=lambda: settings)
        users = UserStore(settings.tracker_db_path)

        users.create_user(
            ClientUserCreate(
                username="iso_client",
                password="secret123pass",
                role=ClientRole.CLIENT,
                project_ids=[p1.id],
            )
        )
        login = users.login("iso_client", "secret123pass")
        assert login is not None

        with TestClient(app) as tc:
            tc.p1_id = p1.id  # type: ignore[attr-defined]
            tc.p2_id = p2.id  # type: ignore[attr-defined]
            tc.token = login.token  # type: ignore[attr-defined]
            yield tc

    @pytest.mark.parametrize("suffix", _ISOLATED_SUFFIXES)
    def test_unassigned_project_returns_404(self, tc_iso, suffix):
        tc = tc_iso
        resp = tc.get(
            f"/api/projects/{tc.p2_id}/{suffix}",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code == 404, f"/{suffix} returned {resp.status_code} for unassigned"

    @pytest.mark.parametrize("suffix", _ISOLATED_SUFFIXES)
    def test_assigned_project_not_404(self, tc_iso, suffix):
        tc = tc_iso
        resp = tc.get(
            f"/api/projects/{tc.p1_id}/{suffix}",
            headers={"Authorization": f"Bearer {tc.token}"},
        )
        assert resp.status_code != 404, f"/{suffix} returned 404 for assigned project"
