import json

import httpx

BASE = "http://127.0.0.1:8000"
c = httpx.Client(base_url=BASE, timeout=90)

print("health:", c.get("/health").json())

r = c.post("/api/auth/login", json={"username": "kefu01", "password": "123456"})
print("login:", r.status_code, r.json()["user"])
token = r.json()["token"]
H = {"Authorization": "Bearer " + token}

r = c.get("/api/tickets", headers=H, params={"page_size": 3})
print("list:", r.status_code, r.json()["total"], [t["title"][:16] for t in r.json()["items"]])

r = c.get("/api/stats/overview", headers=H)
print("stats:", r.status_code, json.dumps(r.json(), ensure_ascii=False)[:400])

r = c.get("/api/kb/search", headers=H, params={"q": "退款多久到账", "k": 2})
print("kb hits:", r.status_code, [(h["doc_title"], h["score"]) for h in r.json()["hits"]])

r = c.get("/api/tickets/2", headers=H)
print("detail:", r.status_code, r.json()["status"], len(r.json()["messages"]))

r = c.post("/api/tickets/2/suggest", headers=H)
print("suggest:", r.status_code)
d = r.json()
print("decision:", d["decision"], "| refuse:", d["draft"].get("refuse"), "| content:", d["draft"]["content"][:80])
print("citations:", d["draft"]["citations"])
