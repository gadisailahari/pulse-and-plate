"""Security checks. Needs an empty PostgreSQL database: DATABASE_URL=... python -m pytest tests  (AI calls are replaced by a stub)."""
import os
os.environ.update(ADMIN_KEY="test-admin-key-123", HUB_ID="doc", HUB_PIN="test-hub-pin", FRONTEND_URL="https://site.test", PATIENT_SECRET="test-only")
import pytest
from fastapi.testclient import TestClient
from app import main, security, plan_routes as PR, plan_db

SITE = "https://site.test"
PROFILE = dict(main.SCENARIOS[1]["profile"])
STAFF = [("GET", p) for p in ("/assessments", "/assessments/1", "/usability-reviews", "/usability-summary", "/plan/status", "/review/pending", "/study/status",
         "/study/summary", "/study/raters", "/selftest", "/selftest/export", "/clinician/requests", "/clinician/patients", "/clinician/patient/1", "/eval/config", "/eval/frozen",
         "/eval/status", "/eval/export.csv", "/hub/tasks", "/hub/summary", "/hub/patients", "/hub/patients/1", "/hub/doctors", "/hub/db/tables", "/hub/db/patients", "/hub/db/patients/csv")]
STAFF += [("POST", p) for p in ("/review/1", "/study/generate", "/study/raters", "/clinician/requests/1/answer", "/benchmark", "/eval/freeze", "/eval/start",
          "/hub/tasks/x/done", "/hub/tasks/x/reopen", "/hub/requests/1/answer", "/hub/plans/1/review")]
PUBLIC = {"/health", "/assess", "/scenarios", "/usability-review", "/plan", "/chat", "/feedback", "/plan/{plan_id}", "/study/task", "/ratings",
          "/checkin", "/ask-clinician", "/ask-clinician/{rid}", "/diet/parse", "/diet/search", "/hub/login"}


@pytest.fixture(scope="module")
def c():
    with TestClient(main.app) as client: yield client


@pytest.fixture(autouse=True)
def fresh():
    security._hits.clear()


def visit(c, **h):
    r = c.post("/assess", json={"name": "Test", "profile": PROFILE}, headers=h); assert r.status_code == 200, r.text
    d = r.json(); pid = plan_db.save_plan(d["id"], None, "t", "rejected_fallback", {}, None, "secret plan", None, None, 0)
    return d["id"], d["claim_token"], pid


def account(c, pin="482915"):
    r = c.post("/account/register", json={"pin": pin, "display_name": "Asha"}); assert r.status_code == 200, r.text
    return r.json()


def auth(t): return {"Authorization": "Bearer " + t}


def test_every_route_is_known_and_staff_ones_are_hidden(c):
    listed = {p for _, p in STAFF}
    for r in main.app.routes:
        assert r.path in PUBLIC or r.path.startswith("/account/") or any(security_dep(r)), r.path
    for m, p in STAFF:
        for kw in ({}, {"params": {"key": "test-admin-key-123"}}, {"headers": {"X-Admin-Key": "wrong"}}, {"headers": auth("a.b")}):
            r = c.request(m, p, **kw); assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), (m, p, r.text)
    for p in ("/docs", "/redoc", "/openapi.json", "/hub/status"): assert c.get(p).status_code == 404


def security_dep(route):
    from app.hub import require_hub
    return [d for d in route.dependant.dependencies if d.call in (security.require_staff, require_hub)]


def test_staff_key_fails_closed(c, monkeypatch):
    assert c.get("/assessments", headers={"X-Admin-Key": "test-admin-key-123"}).status_code == 200
    monkeypatch.setattr(security, "ADMIN_KEY", "")
    assert c.get("/assessments").status_code == 404
    assert c.get("/assessments", headers={"X-Admin-Key": ""}).status_code == 404


def test_hub_login_opens_staff_routes(c):
    t = c.post("/hub/login", json={"id": "doc", "pin": "test-hub-pin"}).json()["token"]
    for p in ("/assessments", "/hub/summary", "/clinician/patients", "/review/pending", "/hub/db/patients/csv", "/eval/status"):
        assert c.get(p, headers=auth(t)).status_code == 200, p


def test_hub_guessing_is_limited_even_with_fake_forwarded_address(c):
    codes = [c.post("/hub/login", json={"id": "doc", "pin": "no"}, headers={"X-Forwarded-For": f"1.2.3.{i}", "X-Real-IP": "9.9.9.9"}).status_code for i in range(7)]
    assert codes == [401] * 5 + [429] * 2


def test_plans_cannot_be_opened_by_guessing_the_number(c):
    aid, tok, pid = visit(c); _, other, _ = visit(c); me = account(c)["token"]
    tries = [("GET", f"/plan/{pid}", None), ("POST", "/plan", {"assessment_id": aid}), ("POST", "/chat", {"plan_id": pid, "message": "why"}),
             ("POST", "/feedback", {"plan_id": pid, "clarity": 3, "relevance": 3, "practicality": 3}),
             ("POST", "/checkin", {"plan_id": pid, "followed": "yes", "energy": 3, "comfort": 3}), ("POST", "/ask-clinician", {"plan_id": pid, "question": "hello there"})]
    for m, p, b in tries:
        for h in ({}, {"X-Visit-Token": other}, {"X-Visit-Token": "é".encode()}, auth(me)):
            assert c.request(m, p, json=b, headers=h).status_code == 404, (p, h)
    assert c.get(f"/plan/{pid}", headers={"X-Visit-Token": tok}).json()["text"] == "secret plan"


def test_the_patients_own_flow_still_works(c, monkeypatch):
    def stub(*a, **k): raise RuntimeError("AI off in tests")
    monkeypatch.setattr(PR, "LLM_FN", stub)
    aid, tok, _ = visit(c); h = {"X-Visit-Token": tok}
    p = c.post("/plan", json={"assessment_id": aid}, headers=h); assert p.status_code == 200, p.text
    pid = p.json()["plan_id"]
    k = c.post("/checkin", json={"plan_id": pid, "followed": "yes", "energy": 4, "comfort": 4, "email": None}, headers=h); assert k.status_code == 200, k.text
    assert c.get(f"/plan/{k.json()['plan_id']}", headers={"X-Visit-Token": k.json()["visit_token"]}).status_code == 200
    a = c.post("/ask-clinician", json={"plan_id": pid, "question": "Can I eat bananas?"}, headers=h).json()
    assert c.get(f"/ask-clinician/{a['request_id']}", params={"token": a["token"]}).status_code == 200
    assert c.get(f"/ask-clinician/{a['request_id']}", params={"token": "x" * 22}).status_code == 404
    assert c.post("/feedback", json={"plan_id": pid, "clarity": 5, "relevance": 5, "practicality": 5}, headers=h).status_code == 200
    me = auth(account(c)["token"])
    assert c.post("/account/claim", json={"assessment_id": aid, "claim_token": tok}, headers=me).status_code == 200
    assert c.get(f"/plan/{pid}", headers=me).status_code == 200


def test_pin_rules_and_sign_out_on_change(c):
    for bad in ("1234", "111111", "123456", "987654", "12ab56", "٣٣١٤٥٩"): assert c.post("/account/register", json={"pin": bad}).status_code == 422, bad
    me = account(c); h = auth(me["token"])
    assert c.get("/account/me", headers=h).status_code == 200
    n = c.post("/account/change-pin", json={"old_pin": "482915", "new_pin": "739104"}, headers=h).json()["token"]
    assert c.get("/account/me", headers=h).status_code == 401 and c.get("/account/me", headers=auth(n)).status_code == 200
    codes = [c.post("/account/new-recovery-key", json={"pin": "000001"}, headers=auth(n)).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert c.post("/account/login", json={"patient_code": me["patient_code"], "pin": "739104"}).status_code == 200


def test_old_four_digit_pins_can_still_sign_in(c):
    from app import accounts
    me = account(c); salt = "00" * 16
    accounts._q("UPDATE patients SET pin_salt=%s, pin_hash=%s WHERE patient_code=%s", (salt, accounts._hash("4821", salt), me["patient_code"]), commit=True)
    assert c.post("/account/login", json={"patient_code": me["patient_code"], "pin": "4821"}).status_code == 200


def test_form_input_is_checked_and_cleaned(c):
    for k, v in (("RIDAGEYR", -5), ("BMXBMI", 1e9), ("RIAGENDR", 7), ("DR1TSODI", "abc")):
        assert c.post("/assess", json={"profile": {**PROFILE, k: v}}).status_code == 422, k
    assert c.post("/assess", json={"name": "x" * 81, "profile": PROFILE}).status_code == 422
    r = c.post("/assess", json={"name": "A\x00b\x1b[31m", "profile": PROFILE}); assert r.status_code == 200
    from app import database; assert database.get_assessment(r.json()["id"])["name"] == "Ab[31m"
    assert c.post("/usability-review", json={"scenario_label": "x", "clarity_rating": 99, "relevance_rating": 1, "practicality_rating": 1}).status_code == 422
    assert c.post("/assess", content=b"{" + b" " * 300000, headers={"Content-Type": "application/json"}).status_code == 413


def test_csv_formulas_are_neutralised(c):
    c.post("/assess", json={"name": "=HYPERLINK(1)", "profile": PROFILE})
    out = c.get("/hub/db/assessments/csv", headers=auth(c.post("/hub/login", json={"id": "doc", "pin": "test-hub-pin"}).json()["token"])).text
    assert "'=HYPERLINK(1)" in out and ",=HYPERLINK" not in out


def test_only_our_site_may_call_and_headers_are_set(c):
    pre = lambda o: c.options("/assess", headers={"Origin": o, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-visit-token,content-type,authorization"})
    assert pre(SITE).headers["access-control-allow-origin"] == SITE
    assert "access-control-allow-origin" not in pre("https://evil.test").headers
    h = c.get("/health").headers
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"
    assert c.get("/hub/tasks", headers={"Origin": SITE}).headers["access-control-allow-origin"] == SITE


def test_rate_limit(c):
    codes = [c.get("/scenarios").status_code for _ in range(21)]
    assert codes[-1] == 429 and codes[0] == 200


def test_only_the_rater_can_see_or_change_their_ratings(c):
    staff = {"X-Admin-Key": "test-admin-key-123"}
    plan_db.save_study_item("CODE1", "s", "p", "template", "plan text", None, None, "template", 0)
    make = lambda who: c.post("/study/raters", json={"rater_id": who}, headers=staff).json()["code"]
    body = {"rater_id": "R1", "plan_code": "CODE1", **{k: 5 for k in ("clarity", "relevance", "practicality", "adherence", "safety")}}
    task = lambda code, who="R1": c.get("/study/task", params={"rater": who}, headers={"X-Rater-Code": code} if code else {}).status_code
    save = lambda code, **k: c.post("/ratings", json={**body, **k}, headers={"X-Rater-Code": code} if code else {}).status_code
    mine, other = make("R1"), make("R2")
    assert task(mine) == 200 and save(mine) == 200 and save(mine.lower().replace("-", " ")) == 200
    for bad in (None, "", "AAAA-BBBB-CCCC", other): assert task(bad) == 401 and save(bad, clarity=1) == 401, bad
    assert task(mine, "R9") == 401 and task("WRONG") == 401
    assert task(mine) == 429                                     # ten wrong tries: guessing stops
    security._hits.clear()
    def clarity():
        from app.database import get_conn
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT clarity FROM plan_ratings WHERE rater_id='R1'"); return [r["clarity"] for r in cur.fetchall()]
    assert clarity() == [5]
    new = make("R1"); assert task(mine) == 401 and task(new) == 200 and clarity() == [5]
    listed = c.get("/study/raters", headers=staff).json()
    assert {"rater_id": "R1", "has_code": True, "ratings": 1} in listed and "hash" not in str(listed)
    assert c.post("/study/raters", json={"rater_id": "<b>x"}, headers=staff).status_code == 422
    assert "x-rater-code" in c.options("/ratings", headers={"Origin": SITE, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-rater-code,content-type"}).headers["access-control-allow-headers"].lower()
