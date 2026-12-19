from dataclasses import dataclass, field


@dataclass
class Parameter:
    """One datasheet limit, e.g. RDS(on) max 1.45 mΩ at VGS=10 V.

    min/typ/max are stored in SI base units (Ω, A, V ...), so 1.45 mΩ is 0.00145.
    `unit` keeps the unit as printed in the datasheet, for display.
    """
    part: str
    page: int
    symbol: str
    unit: str
    base_unit: str | None
    min: float | None = None
    typ: float | None = None
    max: float | None = None
    name: str = ""
    conditions: str = ""
    issues: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "needs_review" if self.issues else "verified"
