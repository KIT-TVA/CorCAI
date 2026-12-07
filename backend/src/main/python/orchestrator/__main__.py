"""Serve the editor over a private request/response pipe owned by the backend."""

import asyncio
import json
import os
import sys
import traceback
from functools import partial

from .api import route
from .prover import verify
from .repairer import gateway
from .storage import Store, WorkflowError, encode
from .workflow import Workflows


async def main():
    # Reserve stdout for responses even when shared JVM libraries write to System.out.
    pipe = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    if sys.platform == "win32":
        async def readline():
            return await asyncio.to_thread(sys.stdin.buffer.readline)
    else:
        reader = asyncio.StreamReader(limit=sys.maxsize)
        await asyncio.get_running_loop().connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin.buffer)
        readline = reader.readline
    config = json.loads(await readline())
    service = Workflows(Store(config["directory"]), partial(verify, settings=config["proof"]),
                        agent=partial(gateway, port=config["repairPort"], provider=config["repairProvider"],
                                      model=config["repairModel"], timeout=config["agentTimeout"]),
                        agent_timeout=config["agentTimeout"], verification_timeout=config["verificationTimeout"])
    while line := await readline():
        try:
            request = json.loads(line)
            status, body = await route(service, config["development"], **request)
        except WorkflowError as error:
            status, body = error.status, {"message": str(error)}
        except Exception:
            traceback.print_exc(file=sys.stderr)
            status, body = 500, {"message": "Workflow operation failed"}
        print(encode(dict(status=status, body=body)), file=pipe, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
