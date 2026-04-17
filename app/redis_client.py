import asyncio
import json
import os
import aioredis
from app.config import settings


class RedisWorker:
    def __init__(self, max_concurrency: int = 10):
        self.redis = None
        self.consumer_group = "fastapi-workers"
        self.consumer_name = f"worker-{os.getpid()}"
        self.sem = asyncio.Semaphore(max_concurrency)
        self.running = True

    async def connect(self):
        self.redis = await aioredis.from_url(settings.redis_url, decode_responses=True)

        try:
            await self.redis.xgroup_create(
                settings.job_stream,
                self.consumer_group,
                id="0",
                mkstream=True
            )
        except aioredis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    async def consume(self, process_job_coro):
        asyncio.create_task(self._recover_pending_loop(process_job_coro))

        while self.running:
            try:
                messages = await self.redis.xreadgroup(
                    groupname=self.consumer_group,
                    consumername=self.consumer_name,
                    streams={settings.job_stream: ">"},
                    count=10,
                    block=5000
                )
                

                if not messages:
                    continue

                for stream_data in messages:
                    stream_name = stream_data[0]
                    entries = stream_data[1]

                    for entry in entries:
                        msg_id = entry[0]
                        fields = entry[1]
                        await self.sem.acquire()

                        asyncio.create_task(
                            self._handle_job(msg_id, fields, process_job_coro)
                        )

            except Exception as e:
                print(f"[ERROR] Stream read: {e}")
                await asyncio.sleep(1)

    async def _handle_job(self, msg_id, fields, process_job_coro):
        try:
            job_data = json.loads(fields.get("data", "{}"))
            job_id = job_data.get("job_id")
            
            # Idempotency check
            if await self._is_processed(job_id):
                await self._ack(msg_id)
                return

            result = await process_job_coro(job_data)

            await self.publish_result(result)
            await self._mark_processed(job_id)
            await self._ack(msg_id)

        except Exception as e:
            print(f"[ERROR] Job failed {msg_id}: {e}")

            retry_count = int(fields.get("retry", 0))

            if retry_count < 3:
                await self.redis.xadd(
                    settings.job_stream,
                    {
                        "data": json.dumps(job_data),
                        "retry": retry_count + 1
                    }
                )
            else:
                await self.redis.xadd(
                    settings.dead_letter_stream,
                    {
                        "data": json.dumps(job_data),
                        "error": str(e)
                    }
                )

            await self._ack(msg_id)

        finally:
            self.sem.release()

    async def _ack(self, msg_id):
        await self.redis.xack(settings.job_stream, self.consumer_group, msg_id)

    async def publish_result(self, result: dict):
        await self.redis.xadd(
            settings.result_stream,
            {"data": json.dumps(result)}
        )

    async def _is_processed(self, job_id):
        if not job_id:
            return False
        return await self.redis.sismember("processed_jobs", job_id)

    async def _mark_processed(self, job_id):
        if job_id:
            await self.redis.sadd("processed_jobs", job_id)

    async def _recover_pending_loop(self, process_job_coro):
        while self.running:
            try:
                pending = await self.redis.xpending_range(
                    settings.job_stream,
                    self.consumer_group,
                    min="-",
                    max="+",
                    count=10
                )
                if not pending:  #  nothing to recover, skip silently
                    await asyncio.sleep(10)
                    continue

                for msg in pending:
                    try:
                        msg_id = msg[0]
                        idle = msg[2]

                        # SAFETY CHECK
                        if idle is None:
                            continue

                        if int(idle) > 60000:
                            claimed = await self.redis.xclaim(
                                settings.job_stream,
                                self.consumer_group,
                                self.consumer_name,
                                min_idle_time=60000,
                                message_ids=[msg_id]
                            )

                            for stream_name, entries in claimed:
                                for entry in entries:
                                    inner_msg_id = entry[0]
                                    fields = entry[1]

                                    await self.sem.acquire()
                                    asyncio.create_task(
                                        self._handle_job(inner_msg_id, fields, process_job_coro)
                                    )

                    except Exception as inner:
                        print(f"[ERROR] Recovery item failed: {inner}")

            except Exception as e:
                print(f"[ERROR] Recovery loop: {repr(e)}")

            await asyncio.sleep(10)

    async def close(self):
        self.running = False
        if self.redis:
            await self.redis.close()
