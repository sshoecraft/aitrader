"""aitrader-memory: the one process that opens an instance's memory store.

    POST /context    {tool, tool_input, tool_response, session_id, transcript_path, tool_use_id}
                     -> {"context": "<the block, or empty>"}
    POST /utterance  {prompt, session_id}: what the owner typed, kept verbatim
    GET  /health     the store, the writer's cursors, labels waiting

Three things run here (docs/memory.md):
  - the writer: every few seconds, broker.db and control.db read from their
    cursors into the store (writer.py);
  - the block for a hook: the instruments a broker or control read put in
    front of the trader, each searched with its own names as the cue, the
    session's transcript as `present`;
  - the labeller: once the trader has moved on from a block (its next wait,
    or ten calls), its reply read from the transcript and handed to
    `reply()` with `present` = the transcript before the block, the block
    left out.

A hook is a new process every time and aimemory's embedder takes seconds to
load, which is why this is a service. It reads the broker's and the control
plane's databases and never calls either. Procedures are off: a stored
winning tool sequence would be a strategy written by code.
"""

import json
import logging
import os
import sys
import threading
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from aitrader import __version__
from aitrader.broker import config as broker_config
from aitrader.memory import config, transcript
from aitrader.memory.writer import Writer, readonly

log = logging.getLogger("aitrader.memory")

app = FastAPI(title="aitrader-memory", version=__version__)
IDENTITY = "trader"
WRITE_EVERY_SEC = 5.0
LABEL_EVERY_SEC = 60.0
LABEL_GIVE_UP_SEC = 6 * 3600
MAX_INSTRUMENTS = 3

ROOT = None          # the MemorySystem opened in main
LOCAL = threading.local()
WRITER = None
BROKER_DB = None
PENDING_PATH = None
PENDING = []
PENDING_LOCK = threading.Lock()
STATUS = {"writer_error": None, "labeller_error": None, "labelled": 0, "blocks": 0}


def memory():
    """This thread's handle (a SQLite connection belongs to its thread)."""
    handle = getattr(LOCAL, "handle", None)
    if handle is None:
        handle = LOCAL.handle = ROOT.for_thread()
    return handle


# -- instruments in front of the trader ------------------------------------

def walk(value, found):
    if isinstance(value, dict):
        if isinstance(value.get("instrument_id"), int):
            found.append(value["instrument_id"])
        for v in value.values():
            walk(v, found)
    elif isinstance(value, list):
        for v in value:
            walk(v, found)
    elif isinstance(value, str) and value[:1] in "[{":
        try:
            walk(json.loads(value), found)
        except ValueError:
            pass


def instruments(tool_input, tool_response):
    """The broker instruments a call named, in order, each with its names."""
    ids = []
    walk(tool_input, ids)
    walk(tool_response, ids)
    ids = list(dict.fromkeys(ids))[:MAX_INSTRUMENTS]
    if not ids:
        return []
    with readonly(BROKER_DB) as db:
        rows = {r["id"]: r for r in db.execute(
            f"SELECT id, symbol, local_symbol, sec_type FROM instruments WHERE id IN ({','.join('?' * len(ids))})",
            ids)}
    return [rows[i] for i in ids if i in rows]


def cue(row):
    names = [row["symbol"], row["local_symbol"]]
    return " ".join(dict.fromkeys(n for n in names if n))


@app.post("/context")
async def context(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    from starlette.concurrency import run_in_threadpool
    return {"context": await run_in_threadpool(block_for, body)}


def block_for(body):
    found = instruments(body.get("tool_input"), body.get("tool_response"))
    if not found:
        return ""
    path = body.get("transcript_path") or ""
    present = transcript.text(transcript.read(path)) if path else ""
    texts = []
    for row in found:
        block = memory().context(cue(row), episode=WRITER.episode(row["id"]), present=present + "\n".join(texts))
        if not block:
            continue
        texts.append(block.text)
        STATUS["blocks"] += 1
        if block.request_id and path and body.get("tool_use_id"):
            with PENDING_LOCK:
                PENDING.append({"request_id": block.request_id, "transcript": path,
                                "tool_use_id": body["tool_use_id"], "block": block.text, "at": time.time()})
                save_pending()
    return "\n\n".join(texts)


@app.post("/utterance")
async def utterance(request: Request):
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body must be JSON"}, 400)
    text = str(body.get("prompt") or "").strip()
    if not text or text.lower() in ("begin", "continue"):
        return {"kept": False}
    from starlette.concurrency import run_in_threadpool
    await run_in_threadpool(lambda: memory().remember(text, kind="utterance", attribution="user",
                                                      source=f"session:{body.get('session_id') or ''}"))
    return {"kept": True}


@app.get("/health")
def health():
    with PENDING_LOCK:
        waiting = len(PENDING)
    return {"version": __version__, "healthy": STATUS["writer_error"] is None, "cursors": WRITER.state["cursors"],
            "written": WRITER.written, "blocks": STATUS["blocks"], "labels_waiting": waiting,
            "labelled": STATUS["labelled"], "writer_error": STATUS["writer_error"],
            "labeller_error": STATUS["labeller_error"]}


# -- the labeller -----------------------------------------------------------

def save_pending():
    tmp = PENDING_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(PENDING, fh)
    os.replace(tmp, PENDING_PATH)


def label_once():
    with PENDING_LOCK:
        items = list(PENDING)
    done = []
    for item in items:
        rows = transcript.read(item["transcript"])
        at = transcript.result_index(rows, item["tool_use_id"])
        old = time.time() - item["at"] > LABEL_GIVE_UP_SEC
        if at is None:
            if old:
                done.append(item)
            continue
        text, args, complete = transcript.reply_span(rows, at)
        if not complete and not old:
            continue
        present = transcript.text(rows[:at + 1]).replace(item["block"], "")
        memory().reply(item["request_id"], text, present=present, tool_args=args)
        STATUS["labelled"] += 1
        done.append(item)
    if done:
        with PENDING_LOCK:
            PENDING[:] = [p for p in PENDING if p not in done]
            save_pending()


def loop(name, every, job):
    while True:
        try:
            job()
            STATUS[f"{name}_error"] = None
        except Exception as exc:          # noqa: BLE001 -- reported in /health, retried next pass
            STATUS[f"{name}_error"] = f"{type(exc).__name__}: {exc}"
            log.exception("%s failed", name)
        time.sleep(every)


def main():
    global ROOT, WRITER, BROKER_DB, PENDING_PATH
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("aitrader").setLevel(logging.INFO)
    cfg = config.load()
    if cfg["memory"] is None:
        log.error("not starting: %s", broker_config.absent("memory"))
        sys.exit(2)
    # A stored winning tool sequence would be a playbook chosen by
    # survivorship: off, before aimemory reads its config.
    os.environ["AIMEM_PROCEDURES"] = "0"
    import uvicorn
    from aimemory import MemorySystem

    m = cfg["memory"]
    os.makedirs(m["state_dir"], exist_ok=True)
    ROOT = MemorySystem.open(config.db_path(m), identity=IDENTITY)
    BROKER_DB = broker_config.db_path(cfg["broker"])
    WRITER = Writer(None, BROKER_DB, cfg["control_db"], config.state_path(m))
    PENDING_PATH = os.path.join(m["state_dir"], "labels.json")
    if os.path.exists(PENDING_PATH):
        with open(PENDING_PATH, encoding="utf-8") as fh:
            PENDING.extend(json.load(fh))

    def write():
        WRITER.poll()

    def writer_thread():
        WRITER.memory = memory()
        loop("writer", WRITE_EVERY_SEC, write)

    threading.Thread(target=writer_thread, name="writer", daemon=True).start()
    threading.Thread(target=loop, args=("labeller", LABEL_EVERY_SEC, label_once), name="labeller",
                     daemon=True).start()
    host, port = config.listen_address(m)
    log.info("aitrader-memory %s: %s, broker.db %s, control.db %s, listening on %s:%d", __version__,
             config.db_path(m), BROKER_DB, cfg["control_db"], host, port)
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        ROOT.close()


if __name__ == "__main__":
    main()
