"""`python -m app.reembed` shows how many stories were embedded by a different model; `--yes` re-embeds them.

Run it once after switching EMBEDDING_PROVIDER or EMBEDDING_MODEL. Each story is replaced in place, so search keeps working
while it runs, and it can be stopped and started again. A real provider charges for this.

The vector column has a fixed size. If the new model's size differs from the database's, change EMBEDDING_DIM *before*
creating the database, or write a migration for an existing one; this command stops rather than guess.
"""
import asyncio
import sys

from sqlalchemy import func, or_, select

from app.ai.base import AIProviderError
from app.ai.factory import get_embedder
from app.core.config import get_settings
from app.db.session import dispose_engine, get_sessionmaker
from app.models.article import Article, ArticleEmbedding
from app.news.ingestion import embed_missing, embedding_text


async def reembed(db, embedder, dim: int, batch: int = 100) -> int:
    """Replace every embedding made by another model. Commits after each batch. Returns how many were replaced."""
    done = 0
    while True:
        rows = (await db.execute(
            select(ArticleEmbedding, Article).join(Article, Article.id == ArticleEmbedding.article_id)
            .where(ArticleEmbedding.embedding_model != embedder.model).limit(batch))).all()
        if not rows:
            return done
        vectors = await embedder.embed([embedding_text(a.title, a.description, a.content) for _, a in rows])
        if len(vectors) != len(rows) or any(len(v) != dim for v in vectors):
            raise AIProviderError(f"The model did not return {dim}-dimensional vectors. Check EMBEDDING_DIM and the database column.")
        for (row, _), vector in zip(rows, vectors):
            row.embedding, row.embedding_model = vector, embedder.model
        await db.commit()
        done += len(rows)
        print(f"re-embedded {done}", flush=True)


async def run(apply: bool) -> None:
    s = get_settings()
    embedder = get_embedder()
    async with get_sessionmaker()() as db:
        stale = (await db.execute(select(func.count()).select_from(ArticleEmbedding).where(ArticleEmbedding.embedding_model != embedder.model))).scalar_one()
        missing = (await db.execute(select(func.count()).select_from(Article).outerjoin(ArticleEmbedding, ArticleEmbedding.article_id == Article.id).where(or_(ArticleEmbedding.id.is_(None))))).scalar_one()
        print(f"current model: {embedder.model} ({s.embedding_dim} dimensions)\nfrom another model: {stale}\nwithout an embedding: {missing}")
        if not apply:
            print("\nNothing was changed. Run again with --yes to re-embed.")
        else:
            try:
                await reembed(db, embedder, s.embedding_dim)
                while await embed_missing(db, embedder):
                    pass
                print("Done.")
            except AIProviderError as exc:
                print(f"Stopped: {exc}")
                raise SystemExit(1)
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(run("--yes" in sys.argv[1:]))
