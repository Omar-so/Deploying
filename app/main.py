from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.redis_client import RedisWorker
from app.pipline import ImageTranslationPipeline
import asyncio

worker = RedisWorker()
pipeline = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await worker.connect()
    global pipeline
    pipeline = ImageTranslationPipeline(worker.redis)
    # Start consumer in background task
    task = asyncio.create_task(worker.consume(pipeline.process))
    yield
    # Shutdown
    task.cancel()
    await worker.close()

app = FastAPI(lifespan=lifespan)

@app.get("/health")
async def health():
    return {"status": "ok"}