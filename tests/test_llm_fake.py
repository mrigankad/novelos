"""The deterministic fake provider: every prompt family gets a reply its real parser accepts.

The prompts here are the real constants and specs from the runtime, so a change to a parser or
to a prompt marker shows up as a failing test instead of a silent E2E flake.
"""

import json
import re

import llm_fake
import pytest
from llm_client import LLMClient, LLMError

from server.agents import extract as codex_extract
from server.agents import judge, outline, reflect, rerank, suggest
from server.agents import memory as mem

CHAPTER = (
    "Mara reached the harbour before dawn and found the boat gone. She stood on the wet planks for a long "
    "time, reading the rope marks in the mud.\n\n"
    "The letter in her coat said Thursday. Today was Thursday, and nobody had told her why.\n\n"
    "She turned back toward the town, counting the lamps as she went."
)


def _user(*sections: str) -> str:
    return "\n\n".join(sections)


def _chapter_user(spec: str) -> str:
    return _user("## Book\nThe Glass Orchard, Literary", f"## Current chapter text\n{CHAPTER}", f"## Your task\n{spec}")


# ----------------------------------------------------------------- switching

def test_fake_is_never_selected_by_default(monkeypatch):
    for var in ("NOVEL_OS_LLM", "NOVEL_OS_LLM_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
                "GEMINI_API_KEY", "GOOGLE_API_KEY", "NOVEL_OS_API_KEY", "NOVEL_OS_BASE_URL"):
        monkeypatch.delenv(var, raising=False)
    assert llm_fake.forced() is False
    try:
        client = LLMClient()
    except LLMError:
        return  # no provider at all: the fake did not step in
    assert client.provider_name != "fake"


def test_env_forces_fake_for_every_call(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM", "fake")
    client = LLMClient(provider="anthropic", api_key="not-used")
    assert client.provider_name == "fake"
    assert "PREFER" in client.complete("PREFER: A or PREFER: B", "compare")


def test_explicit_provider_fake_needs_no_key(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    client = LLMClient(provider="fake")
    assert client.model == llm_fake.FAKE_MODEL
    planner = "Split the question into 2 to 4 focused web search queries that together answer it."
    assert client.complete(planner, "Question: why?").startswith("[")


def test_unknown_env_value_does_not_force_fake(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM", "fakeish")
    assert llm_fake.forced() is False


# ----------------------------------------------------------------- planning

def test_plan_reply_parses_into_synopsis_and_budgeted_beats():
    spec = ("Plan this chapter. Reply in exactly this format and nothing else:\n"
            "SYNOPSIS: <two or three sentences>\nBEATS:\n- <beat> | ~<words> words\n"
            "(5 to 9 beats. Give each beat a word budget; the budgets should add up to about 2000 words.)")
    raw = llm_fake.reply("You are the Architect.", _user("## Book\nX", f"## Your task\n{spec}"))
    syn = re.search(r"SYNOPSIS:\s*(.+?)(?:\n\s*BEATS:|\Z)", raw, re.S)
    beats = outline.budgeted_beats(outline.parse_beats(outline.bullet_lines(raw.split("BEATS:", 1)[1])), 2000)
    assert syn and syn.group(1).strip()
    assert 5 <= len(beats) <= 9
    assert abs(sum(b["words"] for b in beats) - 2000) <= 2000 * 0.02


# ----------------------------------------------------------------- drafting

def test_beat_draft_starts_with_its_beat_and_meets_its_budget():
    item = {"text": "Mara finds the boat gone", "words": 120}
    user = "## Draft so far (its end)\n...\n\n## Your task\n" + outline.beat_spec(0, 3, item)
    prose = llm_fake.reply("Scribe system", user)
    assert prose.startswith("Mara finds the boat gone.")
    assert "SCRIBE_STATE_UPDATE" not in prose
    assert len(prose.split()) >= int(120 * 0.8)


def test_whole_chapter_draft_carries_a_scribe_state_block():
    raw = llm_fake.reply("Scribe", _chapter_user("Write the full chapter prose now, then the [SCRIBE_STATE_UPDATE] block."))
    facts = mem.facts_from_scribe(raw)
    assert facts, "the Scribe state block must yield canon facts"
    assert raw.count("[SCRIBE_STATE_UPDATE]") == 1


def test_fact_extraction_returns_bullets():
    user = "List up to 5 new, specific story facts established in this chapter, one per line starting with '- '.\n\n" + CHAPTER
    bullets = [ln for ln in llm_fake.reply("You extract canon facts from fiction. Reply only with a bulleted list.",
                                           user).splitlines() if ln.startswith("- ")]
    assert 1 <= len(bullets) <= 5


# ----------------------------------------------------------------- editing

@pytest.mark.parametrize("task", ["edit", "revise"])
def test_edit_and_revise_return_the_chapter_in_a_revised_block(task):
    spec = ("Revise this chapter to address the note. Return the FULL revised chapter inside "
            "[REVISED_CHAPTER] ... [/REVISED_CHAPTER], then the [EDITOR_STATE_UPDATE] block.")
    raw = llm_fake.reply("Editor", _chapter_user(spec))
    m = re.search(r"\[REVISED_CHAPTER\](.*?)\[/REVISED_CHAPTER\]", raw, re.S)
    assert m and m.group(1).strip() == CHAPTER
    upd = mem.parse_block_fields(raw, "EDITOR_STATE_UPDATE")
    assert upd.get("Improvements_Made")


def test_replan_keeps_the_plan():
    reply = llm_fake.reply(outline.REPLAN_SYSTEM, "## Beat just written\n- x\n")
    assert reply == "KEEP"
    items = [{"text": "a", "words": 100}, {"text": "b", "words": 100}]
    assert outline.replan_remaining(items, 1, reply, 200) == (items, [])


def test_suggestions_are_verbatim_and_valid():
    spec = suggest.TASK_SPEC
    raw = llm_fake.reply("Editor", _chapter_user(spec))
    items = suggest.validate(suggest.parse(raw), CHAPTER)
    assert items, "the stub should propose at least one line edit"
    assert all(i["quote"] in CHAPTER for i in items)
    assert all(i["replacement"] != i["quote"] for i in items)


# ----------------------------------------------------------------- judges

def test_pairwise_judge_gives_a_usable_verdict():
    seen = []

    def complete(system, user):
        seen.append(system)
        return llm_fake.reply(system, user)

    verdict = judge.pairwise(complete, CHAPTER, CHAPTER + " Extra.", "seed-1")
    assert verdict in (judge.PROPOSED, judge.CURRENT)
    assert seen and "PREFER" in seen[0]


def test_rerank_judge_vote_parses():
    user = rerank.judge_prompt("Mara finds the boat gone", ["fact"], [("Mara", "awake")],
                               ["first candidate", "second candidate"])
    assert rerank.parse_vote(llm_fake.reply(rerank.JUDGE_SYSTEM, user), 2) == 0


def test_adjudication_returns_one_verdict_per_pair():
    user = "Pair 1: the boat was gone.\nPair 2: the boat was there.\nPair 3: ..."
    verdicts = json.loads(llm_fake.reply("STAGE: adjudicate\nYou are given numbered PAIRS.", user))
    assert [v["pair"] for v in verdicts] == [1, 2, 3]
    assert all(v["conflict"] is False for v in verdicts)


def test_codex_extraction_returns_a_json_list():
    user = "## Task\n" + codex_extract.TASK_SPEC
    assert codex_extract.parse(llm_fake.reply("Architect", user)) == []


def test_extraction_stage_returns_a_json_list():
    assert json.loads(llm_fake.reply("STAGE: extract\nYou extract verifiable factual claims", "Chapter 1")) == []


# ----------------------------------------------------------------- checks and voice

def test_continuity_check_reports_pass_with_state():
    raw = llm_fake.reply("Guardian", _chapter_user("Check this chapter for continuity problems against the Codex."))
    report = mem.parse_block_fields(raw, "CONTINUITY_REPORT")
    assert report["Status"] == ["PASS"]
    assert mem.parse_block_fields(raw, "CONTINUITY_STATE_UPDATE").get("New_Facts_Established")


def test_voice_check_reports_a_score():
    raw = llm_fake.reply("Curator", _chapter_user("Assess this chapter's voice against the style guide and end with the [STYLE_STATE_UPDATE] block."))
    assert mem.parse_block_fields(raw, "STYLE_STATE_UPDATE")["Consistency_Score"] == ["91%"]


# ----------------------------------------------------------------- other families

def test_reflections_parse():
    reflections = reflect.parse_reflections(llm_fake.reply(reflect.PROMPT, "chapter text"))
    assert reflections and all(0 < imp <= 1 for imp, _ in reflections)


def test_research_planner_returns_two_queries():
    system = ("You plan web research for a novelist. Split the question into 2 to 4 focused web search queries "
              "that together answer it.")
    queries = json.loads(llm_fake.reply(system, "Book context:\n1920s Lisbon\n\nQuestion: How were trams powered?"))
    assert len(queries) == 2 and all(isinstance(q, str) and q for q in queries)


def test_voice_learning_returns_a_json_object():
    data = json.loads(llm_fake.reply("You are the Style Curator for a novelist.", "Author samples: ..."))
    assert isinstance(data["signature_moves"], list) and isinstance(data["style_guide"], str)


def test_chat_gets_a_plain_reply():
    user = "## Recent conversation in the writers' room\n[author] hi"
    reply = llm_fake.reply("You are the Editor.", user)
    assert reply and "HANDOFF" not in reply


# ----------------------------------------------------------------- streaming

def test_chunks_rebuild_the_full_reply():
    text = "Mara reached the harbour.\n\nThe boat was gone, and she counted the lamps."
    assert "".join(llm_fake.chunks(text)) == text
    assert len(list(llm_fake.chunks(text))) > 1


def test_client_streams_the_same_text_as_complete(monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM", "fake")
    client = LLMClient()
    whole = client.complete("Editor", _chapter_user("Revise this chapter to address the note. [REVISED_CHAPTER]"))
    streamed = list(client.complete_stream("Editor", _chapter_user("Revise this chapter. [REVISED_CHAPTER]")))
    assert len(streamed) > 1
    assert "".join(streamed) == whole


def test_revision_cuts_filler_words_from_the_chapter():
    spec = "Edit this chapter. Return the FULL edited chapter inside [REVISED_CHAPTER] ... [/REVISED_CHAPTER]"
    text = CHAPTER + " It was very late, and the door was really shut."
    raw = llm_fake.reply("Editor", _user("## Current chapter text\n" + text, f"## Your task\n{spec}"))
    revised = re.search(r"\[REVISED_CHAPTER\](.*?)\[/REVISED_CHAPTER\]", raw, re.S).group(1).strip()
    assert "very " not in revised
    assert "It was late, and the door was shut." in revised
    assert mem.parse_block_fields(raw, "EDITOR_STATE_UPDATE")["Improvements_Made"][0].startswith("Cut 2 filler words")
