import re
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from press_digest.ai import pipeline
from press_digest.ai.pipeline import (
    ReponseInexploitable,
    _build_user_prompt,
    _call_llm,
    _ContextUsage,
    _estimate_context,
    _estimate_tokens,
    _format_context_usage,
    _make_user_prompt,
    run_analysis,
)
from press_digest.ai.schemas import DigestOutput, SujetOutput
from press_digest.config import Settings
from press_digest.db.models import RawArticle, Source, Sujet
from press_digest.db.seed import seed_from_profile


def _digest(raw_id: int) -> DigestOutput:
    return DigestOutput(
        sujets=[
            SujetOutput(
                raw_article_ids=[raw_id],
                thematique_code="pol_fam",
                titre_synthese=f"Sujet {raw_id}",
                resume="Résumé.",
                impact_cible="Effet test.",
                priorite=1,
                justification_priorite="Publication institutionnelle.",
            )
        ],
        articles_ignores_ids=[],
    )


def _article_ids(prompt: str) -> list[int]:
    return [int(value) for value in re.findall(r"\[ARTICLE (\d+)\]", prompt)]


def _add_articles(engine: Engine, app_settings: Settings, count: int) -> list[int]:
    seed_from_profile(target_engine=engine, app_settings=app_settings)
    with Session(engine) as session:
        source = session.exec(select(Source)).first()
        assert source is not None and source.id is not None
        ids: list[int] = []
        for index in range(count):
            article = RawArticle(
                source_id=source.id,
                url=f"https://example.org/{index}",
                titre=f"Article {index}",
                extrait_public="Extrait",
                date_publication=datetime.now(UTC),
            )
            session.add(article)
            session.flush()
            assert article.id is not None
            ids.append(article.id)
        session.commit()
    return ids


class _FakeCompletions:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def parse(self, **kwargs: Any) -> SimpleNamespace:
        self.calls.append(kwargs)
        digest = DigestOutput(sujets=[], articles_ignores_ids=[])
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=digest))])


class _FakeClient:
    def __init__(self) -> None:
        self.completions = _FakeCompletions()
        self.beta = SimpleNamespace(chat=SimpleNamespace(completions=self.completions))


class _FakeProgress:
    instances: list[Any] = []

    def __init__(self, *columns: Any, **kwargs: Any) -> None:
        self.updates: list[dict[str, Any]] = []
        self.__class__.instances.append(self)

    def __enter__(self) -> Any:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def add_task(self, description: str, total: int, **fields: Any) -> int:
        return 0

    def update(self, task_id: int, **kwargs: Any) -> None:
        self.updates.append(kwargs)

    def advance(self, task_id: int, amount: int) -> None:
        pass


def test_estimation_reprend_les_trois_blocs() -> None:
    article = RawArticle(
        id=1,
        source_id=10,
        url="https://example.org/article",
        titre="Titre",
        extrait_public="Extrait",
        date_publication=datetime(2026, 12, 24, tzinfo=UTC),
    )
    sujet = Sujet(
        id=2,
        thematique_id=1,
        titre_synthese="Sujet récent",
        resume="Résumé.",
        priorite=1,
    )

    prompt = _make_user_prompt([article], [sujet], {10: "Média"})
    usage = _estimate_context("system", prompt, [sujet], [article])

    assert _build_user_prompt([article], [sujet], {10: "Média"}) == prompt.text
    assert prompt.text == f"{prompt.history}\n\n{prompt.articles}"
    assert usage.system_tokens == _estimate_tokens("system")
    assert usage.history_tokens == _estimate_tokens(prompt.history)
    assert usage.articles_tokens == _estimate_tokens(prompt.articles)
    assert usage.total_tokens == _estimate_tokens("system") + _estimate_tokens(prompt.text)
    assert usage.sujet_count == 1
    assert usage.article_count == 1


def test_format_context_usage_adapte_la_fenetre() -> None:
    usage = _ContextUsage(
        system_tokens=4000,
        history_tokens=20000,
        articles_tokens=21000,
        total_tokens=45000,
        sujet_count=12,
        article_count=15,
    )

    context_window = 350_000
    rendered = _format_context_usage(usage, context_window)

    assert f"~45k/{context_window // 1000}k tokens" in rendered
    assert f"({usage.total_tokens / context_window * 100:.0f} %)" in rendered
    assert "(30 %)" in _format_context_usage(usage, 150_000)


def test_messages_llm_sont_reconstruits_a_chaque_appel(app_settings: Settings) -> None:
    client = _FakeClient()

    _call_llm(app_settings, "system", "premier", client=cast(Any, client))
    _call_llm(app_settings, "second", "second user", client=cast(Any, client))

    assert [call["messages"] for call in client.completions.calls] == [
        [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "premier"},
        ],
        [
            {"role": "system", "content": "second"},
            {"role": "user", "content": "second user"},
        ],
    ]


def test_lot_suivant_recharge_les_sujets_sans_rejouer_les_articles(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_articles(in_memory_engine, app_settings, 2)
    prompts: list[str] = []

    def fake_llm(
        cfg: Settings, system_prompt: str, user_prompt: str, **kwargs: Any
    ) -> DigestOutput:
        prompts.append(user_prompt)
        return _digest(_article_ids(user_prompt)[0])

    monkeypatch.setattr(pipeline, "_call_llm", fake_llm)
    run_analysis(target_engine=in_memory_engine, app_settings=app_settings, batch_size=1)

    assert len(prompts) == 2
    first_id = _article_ids(prompts[0])[0]
    second_id = _article_ids(prompts[1])[0]
    assert first_id != second_id
    assert f"[ARTICLE {first_id}]" not in prompts[1]
    assert f"Sujet {first_id}" in prompts[1]
    assert f"[ARTICLE {second_id}]" in prompts[1]


def test_progression_couvre_aussi_les_sous_lots(
    in_memory_engine: Engine, app_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_articles(in_memory_engine, app_settings, 3)
    _FakeProgress.instances.clear()
    monkeypatch.setattr(pipeline, "Progress", _FakeProgress)

    def fake_llm(
        cfg: Settings, system_prompt: str, user_prompt: str, **kwargs: Any
    ) -> DigestOutput:
        article_ids = _article_ids(user_prompt)
        if len(article_ids) > 1:
            raise ReponseInexploitable("découpage de test")
        return _digest(article_ids[0])

    monkeypatch.setattr(pipeline, "_call_llm", fake_llm)
    run_analysis(
        target_engine=in_memory_engine,
        app_settings=app_settings,
        batch_size=2,
        tentatives=1,
    )

    progress = _FakeProgress.instances[-1]
    context_updates = [update for update in progress.updates if "context" in update]
    assert len(context_updates) == 4
    assert any("sous-lot de 1 article(s)" in update["description"] for update in context_updates)
    assert any(update["description"].startswith("Lot 2/2") for update in context_updates)
    assert all("tokens" in update["context"] for update in context_updates)
    assert all("%" in update["context"] for update in context_updates)
