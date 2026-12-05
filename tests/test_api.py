import httpx


async def test_health_and_readiness(client: httpx.AsyncClient) -> None:
    live = await client.get("/health")
    ready = await client.get("/health/ready")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert ready.status_code == 200
    assert ready.json()["dependencies"]["database"] is True


async def test_preference_memory_round_trip(client: httpx.AsyncClient) -> None:
    created = await client.post("/v1/sessions")
    session_id = created.json()["session_id"]

    response = await client.post(
        "/v1/chat",
        json={
            "session_id": session_id,
            "message": "Remember I want remote backend engineer internships using Python",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["preferences"]["remote_preference"] == "remote"
    assert "Python" in body["preferences"]["skills"]

    stored = await client.get(f"/v1/sessions/{session_id}/preferences")
    assert stored.json()["target_roles"] == ["Backend Engineer"]
    assert stored.json()["experience_level"] == "internship"


async def test_search_is_grounded_and_labels_sample_data(client: httpx.AsyncClient) -> None:
    response = await client.post("/v1/chat", json={"message": "Find LangGraph LLM jobs"})
    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "search_jobs"
    assert body["grounded"] is True
    assert {job["id"] for job in body["jobs"]} == {"sample-ai-002"}
    assert "sample records" in body["message"]
    assert response.headers["X-Request-ID"] == body["request_id"]


async def test_unknown_session_returns_safe_404(client: httpx.AsyncClient) -> None:
    response = await client.get("/v1/sessions/not-real/preferences")
    assert response.status_code == 404
    assert response.json()["error"] == "session_not_found"


async def test_save_job_and_list_saved_jobs(client: httpx.AsyncClient) -> None:
    session_id = (await client.post("/v1/sessions")).json()["session_id"]
    saved = await client.post(
        "/v1/chat",
        json={"session_id": session_id, "message": "Save sample-ai-002"},
    )
    assert saved.status_code == 200
    listed = await client.get(f"/v1/sessions/{session_id}/saved-jobs")
    assert [job["id"] for job in listed.json()] == ["sample-ai-002"]
