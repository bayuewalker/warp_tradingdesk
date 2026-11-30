from __future__ import annotations

from tradedesk.core.schemas import ExecutionResult, SignalDraft


class ExecutorAdapter:
    name = "base"

    def submit(self, draft: SignalDraft) -> ExecutionResult:
        raise NotImplementedError


class NullExecutor(ExecutorAdapter):
    """The only executor the cycle calls. It records that no order was sent."""

    name = "null"

    def submit(self, draft: SignalDraft) -> ExecutionResult:
        del draft
        return ExecutionResult(
            adapter=self.name,
            accepted=False,
            status="not_sent",
            detail="MVP does not place orders.",
        )


class Mt5Gateway(ExecutorAdapter):
    """Phase 3 seam. This build cannot reach a terminal or a broker."""

    name = "mt5"

    def submit(self, draft: SignalDraft) -> ExecutionResult:
        del draft
        return ExecutionResult(
            adapter=self.name,
            accepted=False,
            status="disabled",
            detail="MT5 execution is not part of this build.",
        )


class ThreeCommasAdapter(ExecutorAdapter):
    """Phase 4 seam. Signal Bot versus Smart Trade is undecided, and neither is called."""

    name = "3commas"

    def submit(self, draft: SignalDraft) -> ExecutionResult:
        del draft
        return ExecutionResult(
            adapter=self.name,
            accepted=False,
            status="disabled",
            detail="3Commas execution is not part of this build.",
        )
