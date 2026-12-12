"""Backward-compatible import for the split GUARDIAN-X AI services."""

from app.ai.ai_manager import AIManager


class AIEngine(AIManager):
    """Deprecated name retained so existing imports keep working."""

    def analyze(self, frame, frame_number: int = 1):
        return super().analyze(frame, frame_number)
