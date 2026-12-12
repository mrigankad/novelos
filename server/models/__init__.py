"""All tables. Importing this module registers them with SQLModel.metadata."""

from .agents import Agent, Memory, Message, Run, Thread
from .book import (
    Chapter,
    ChapterVersion,
    CodexEntry,
    CodexLink,
    ContinuityExemption,
    Media,
    PlotThread,
    Project,
)
from .studio import (
    BookMetadata,
    Connection,
    CoverDesign,
    Release,
    ResearchSource,
    ResearchTask,
    VoiceProfile,
    VoiceSample,
)

__all__ = [
    "Agent",
    "BookMetadata",
    "Chapter",
    "ChapterVersion",
    "CodexEntry",
    "CodexLink",
    "Connection",
    "ContinuityExemption",
    "CoverDesign",
    "Media",
    "Memory",
    "Message",
    "PlotThread",
    "Project",
    "Release",
    "ResearchSource",
    "ResearchTask",
    "Run",
    "Thread",
    "VoiceProfile",
    "VoiceSample",
]
from .audio_extra import AudioCast, AudioTrack, Pronunciation  # noqa: F401
from .beta_extra import BetaComment, BetaProgress, BetaReader, BetaRound  # noqa: F401
from .codex_extra import CodexProposal  # noqa: F401
from .continuity_extra import ContinuityCodexSnapshot, ContinuityScan, EntityState, GuardianFinding  # noqa: F401
from .judge_extra import VersionDecision  # noqa: F401
from .publish_extra import MarketingAsset  # noqa: F401
from .settings_extra import RoleDefault  # noqa: F401
from .suggest_extra import Suggestion  # noqa: F401
