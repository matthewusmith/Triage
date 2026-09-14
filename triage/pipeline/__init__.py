from dataclasses import dataclass, field


@dataclass
class RunSummary:
    processed: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)
