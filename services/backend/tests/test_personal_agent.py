def test_followup_goals_keep_settings_and_isolate_accounts(accounts, client):
    names, password = accounts
    def login(index):
        client.post("/api/login", json={"name": names[index], "password": password}).raise_for_status()
    login(0)
    goal = client.post("/api/advice/goals", json={"title": "Review resonance", "steps": ["Read", "Practice"]})
    assert goal.status_code == 201
    key = goal.json()["id"]
    settings = client.get("/api/advice/settings")
    settings.raise_for_status()
    client.put("/api/advice/settings", json=settings.json()).raise_for_status()
    assert client.get("/api/advice/goals").json()[0]["id"] == key
    client.patch("/api/advice/goals/" + key, json={"step_index": 0, "done": True}).raise_for_status()
    assert client.get("/api/advice/goals").json()[0]["steps"][0]["done"]
    login(1)
    assert client.get("/api/advice/goals").json() == []
    assert client.patch("/api/advice/goals/" + key, json={"done": True}).status_code == 404
    assert client.delete("/api/advice/goals/" + key).status_code == 404
    login(0)
    assert client.delete("/api/advice/goals/" + key).status_code == 204
