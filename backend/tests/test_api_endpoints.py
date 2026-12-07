"""FastAPI endpoint contract tests (using mock LLM response for deterministic CI verification)."""

import pathlib
import sys
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

ROOT = pathlib.Path(r"d:\model10101")
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402


def test_api_contracts_status_articles_and_ask():
    with TestClient(app) as client:
        # 1. Status endpoint
        r_status = client.get("/api/v1/status")
        assert r_status.status_code == 200
        st = r_status.json()
        assert st["corpus"]["articles"] == 155
        assert st["corpus"]["chapters"] == 27
        assert st["corpus"]["sections"] == 6

        # 2. Article lookup (2026 O'RQ-1158 Art. 15)
        r_art = client.get("/api/v1/articles/15")
        assert r_art.status_code == 200
        assert "maxsus huquqiy rejim" in r_art.json()["full_text"].lower()

        # 3. Non-existent article 404
        r_404 = client.get("/api/v1/articles/160")
        assert r_404.status_code == 404

        # 4. Ask & OpenAI-compat endpoint with mocked Ollama call
        orig_chat = app.state.agent.llm.chat
        app.state.agent.llm.chat = AsyncMock(
            return_value={
                "content": "<tahlil>27-modda 3-qism</tahlil><javob>Shaxs sud qarorisiz 48 soatdan ortiq ushlab turilishi mumkin emas.\n\nHuquqiy asos: 27-modda 3-qism.</javob>",
                "eval_count": 28,
                "tokens_per_sec": 75.0,
            }
        )
        try:
            r_ask = client.post("/api/v1/ask", json={"question": "Sud qarorisiz necha soat ushlab turish mumkin?"})
            assert r_ask.status_code == 200
            data = r_ask.json()
            assert 27 in data["cited_articles"]
            assert data["citations_detail"][0]["article_number"] == 27

            r_pred = client.post("/api/v1/predict", json={"prompt": "Sud qarorisiz necha soat ushlab turish mumkin?"})
            assert r_pred.status_code == 200
            assert 27 in r_pred.json()["cited_articles"]

            r_fav = client.get("/favicon.ico")
            assert r_fav.status_code == 200

            r_oai = client.post(
                "/v1/chat/completions",
                json={"model": "konstitutsiya-uz", "messages": [{"role": "user", "content": "Sud qarorisiz necha soat?"}]},
            )
            assert r_oai.status_code == 200
            assert "48 soat" in r_oai.json()["choices"][0]["message"]["content"]

            # 5. Multi-turn follow-up retains history in LLM call & enriches retrieval query
            r_followup = client.post(
                "/api/v1/ask",
                json={
                    "question": "Agar u advokat ham so‘rasa-chi?",
                    "history": [
                        {"role": "user", "content": "Fuqaro sud qarorisiz 60 soat ushlab turildi."},
                        {"role": "assistant", "content": "Bu 27-modda 3-qismga zid, 48 soatdan ortiq ushlab turish mumkin emas."},
                    ],
                },
            )
            assert r_followup.status_code == 200
            last_call_kwargs = app.state.agent.llm.chat.call_args.kwargs
            assert last_call_kwargs.get("history") and len(last_call_kwargs["history"]) == 2
        finally:
            app.state.agent.llm.chat = orig_chat
