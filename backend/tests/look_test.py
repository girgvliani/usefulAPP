"""The pixel character's look: saved in the profile, checked, and kept by a customization reset."""
from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)
token = c.post("/auth/register", json={"email": "look@example.com", "password": "look-password-1"}).json()["access_token"]
c.headers["Authorization"] = f"Bearer {token}"

assert c.get("/profile").json()["look"] is None  # the app shows its default until you choose

look = {"skin": 3, "hair": "curly", "hair_color": 0, "shirt": 2}
r = c.patch("/profile", json={"look": look})
assert r.status_code == 200 and r.json()["look"] == look, r.text
assert c.get("/profile").json()["look"] == look

# Other profile changes leave it alone, and it leaves them alone
c.patch("/profile", json={"nickname": "Pixel"})
assert c.get("/profile").json()["look"] == look and c.get("/profile").json()["nickname"] == "Pixel"

for bad in ({"skin": 9}, {"hair": "mohawk"}, {"shirt": -1}):
    assert c.patch("/profile", json={"look": {**look, **bad}}).status_code == 422, bad

# Resetting the stats customization keeps the look
c.delete("/customize")
assert c.get("/profile").json()["look"] == look
print("look ok")
