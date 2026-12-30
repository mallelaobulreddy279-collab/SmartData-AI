import uuid
from fastapi.testclient import TestClient
import main
c = TestClient(main.app)

def account():
    e = {"email": f"{uuid.uuid4().hex}@test.com", "password": "password123"}
    return e, {"Authorization": "Bearer " + c.post("/api/register", json=e).json()["token"]}

def test_workflow_and_isolation():
    _, a = account(); _, b = account()
    i = c.post("/api/datasets", files={"file": ("s.csv", "d,x\n1,2\n1,2\n2,\n3,500\n")}, headers=a).json()["id"]
    assert c.get(f"/api/datasets/{i}", headers=a).json()["duplicates"] == 1
    assert c.get(f"/api/datasets/{i}/report", headers=a).content.startswith(b"%PDF")
    assert c.post(f"/api/datasets/{i}/clean", headers=a).status_code == 200
    assert c.get(f"/api/datasets/{i}/report", headers=b).status_code == 404
    assert c.delete(f"/api/datasets/{i}", headers=b).status_code == 404
    assert c.delete(f"/api/datasets/{i}", headers=a).status_code == 200
    c.post("/api/logout", headers=a)
    assert c.get("/api/datasets", headers=a).status_code == 401

def test_login_rate_limit():
    e, _ = account()
    bad = {**e, "password": "wrongpass1"}
    assert [c.post("/api/login", json=bad).status_code for _ in range(6)] == [401]*5 + [429]
