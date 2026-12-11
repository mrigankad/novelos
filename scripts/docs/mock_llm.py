"""Local OpenAI-compatible endpoint for recording the README GIFs.

The recorder points the real app at this server (OPENAI_BASE_URL), so every agent runs its
normal pipeline: prompts, parsers, streaming and handoffs. Replies come from core/llm_fake.py,
except for the writers' room, where a scripted Scribe and Guardian exchange shows an @mention
handoff. Docs-only; nothing here ships with the app.

    python scripts/docs/mock_llm.py --port 8790
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.llm_fake import reply as fake_reply  # noqa: E402

MODEL = "gpt-6.1-sol"

# Scripted writers' room replies, keyed by the @mention in the author's latest message.
ROOM = {
    "@Scribe": (
        "The letter beat can open on the handwriting. Mara knows her father's hand before she reads "
        "a word, so the reader learns who wrote it in the first line.\n"
        "HANDOFF @Guardian: check the letter's date against the timeline in chapter one."
    ),
    "@Guardian": (
        "The letter is dated the week Mara's father died, which matches chapter one. "
        "No contradiction in the timeline. The brass key is still missing from the boat, so keep it "
        "out of Mara's hands until the harbour scene."
    ),
}


# Chapter one of the sample book. The beat titles are what the Architect plans; the prose is
# what the Scribe writes for each beat. Keyed by the start of the beat title.
PLAN_BEATS = [
    ("Mara reaches the harbour before dawn and finds her father's boat gone", 90),
    ("The brass key slips from her coat between the planks and is lost", 80),
    ("Corin Sayle, the harbourmaster, says the Wren went out on Tuesday", 90),
    ("She reads the rope marks in the mud and decides the boat was not untied", 90),
    ("She climbs to the lodging house with the letter and an empty pocket", 80),
]
BEAT_PROSE = {
    "Mara reaches": (
        "Mara reached the harbour before the light, with her coat buttoned to the throat and the letter "
        "folded in the inside pocket. The berth where the Wren had lain for thirty years was empty. "
        "The water inside the wall was black and still, and it smelled of diesel and kelp."
    ),
    "The brass key": (
        "She dug in the pocket for the brass key to the boat's cabin and felt it slide out through a gap "
        "in her fingers. It rang once on the wood, then was gone between the planks. She knelt and "
        "pressed her face to the cold boards, but there was only dark water beneath."
    ),
    "Corin Sayle": (
        "Corin Sayle came along the quay with a flask in one hand and his cap pulled low. He had known "
        "her father forty years. \"The Wren went out on Tuesday,\" he said, \"before the wind turned. "
        "Nobody saw her come back in.\" He did not look at her when he said it."
    ),
    "She reads the rope": (
        "Mara crouched at the top of the slipway and read the marks in the mud. Two lines, clean and "
        "deep, where a mooring rope had been hauled taut and then let go. Her father never let go of a "
        "rope without making it fast. Whoever had cast the Wren off had known how."
    ),
    "She climbs": (
        "She climbed the steps to the lodging house with the letter in her hand and nothing in her "
        "pocket but the wet ends of her fingers. Through the window a lamp was lit. Somebody inside "
        "was expecting her, and she was not sure yet whether to be glad."
    ),
}


def _beat_prose(user: str) -> str | None:
    m = re.search(r"and only this beat:\n- (.+)", user)
    if not m:
        return None
    beat = m.group(1).strip()
    for key, prose in BEAT_PROSE.items():
        if beat.startswith(key):
            return prose
    return None


def _plan_reply() -> str:
    beats = "\n".join(f"- {title} | ~{words} words" for title, words in PLAN_BEATS)
    return ("SYNOPSIS: Mara comes home to Varra to find her father's boat gone and the harbour "
            "quiet about why. The lost key and the rope marks start the questions she will carry "
            "into the next chapters.\n"
            f"BEATS:\n{beats}")


def _text_of(messages: list[dict]) -> tuple[str, str]:
    system = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
    user = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") != "system")
    return system, user


def _answer(messages: list[dict]) -> str:
    system, user = _text_of(messages)
    if "Recent conversation in the writers' room" in user:
        hits = [(user.rfind(k), k) for k in ROOM if k in user]
        if hits:
            return ROOM[max(hits)[1]]
    if "Plan this chapter." in user:
        return _plan_reply()
    if "You are drafting beat" in user:
        prose = _beat_prose(user)
        if prose:
            return prose
    text = fake_reply(system, user)
    # The canned fallback names the stub; a writing studio should never show that.
    if "stub" in text.lower():
        text = "Noted. I have the chapter in view and will keep the author's rulings in mind."
    return text


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quiet
        return

    def _json(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            return self._json(200, {"object": "list", "data": [{"id": MODEL, "object": "model", "created": 0, "owned_by": "docs"}]})
        return self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(length) or b"{}")
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._json(404, {"error": "not found"})
        text = _answer(req.get("messages", []))
        now = int(time.time())
        usage = {"prompt_tokens": 800, "completion_tokens": max(1, len(text) // 4), "total_tokens": 0}
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        if not req.get("stream"):
            return self._json(200, {
                "id": "chatcmpl-docs", "object": "chat.completion", "created": now, "model": MODEL,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                "usage": usage,
            })
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        chunks = re.findall(r"\S+\s*|\s+", text)
        for chunk in chunks:
            event = {"id": "chatcmpl-docs", "object": "chat.completion.chunk", "created": now, "model": MODEL,
                     "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}]}
            self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.03)
        done = {"id": "chatcmpl-docs", "object": "chat.completion.chunk", "created": now, "model": MODEL,
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage}
        self.wfile.write(f"data: {json.dumps(done)}\n\ndata: [DONE]\n\n".encode())
        self.wfile.flush()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8790)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"mock model endpoint on http://127.0.0.1:{args.port}/v1", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
