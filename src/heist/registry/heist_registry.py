from heist.architecture.arch_heist import ArchHeist


class HeistRegistry:
    def __init__(self) -> None:
        self._types: dict[str, type[ArchHeist]] = {}

    def register(self, heist_type: type[ArchHeist]) -> None:
        if not isinstance(heist_type, type) or not issubclass(heist_type, ArchHeist):
            raise TypeError("heist_type must extend ArchHeist")
        name = self._require_name(heist_type.heist_name())
        if name in self._types:
            raise ValueError(f"Heist already registered: {name}")
        self._types[name] = heist_type

    def get(self, heist_name: str) -> type[ArchHeist] | None:
        return self._types.get(self._require_name(heist_name))

    def descriptors(self) -> tuple[type[ArchHeist], ...]:
        return tuple(self._types[name] for name in sorted(self._types))

    def _require_name(self, value: str) -> str:
        normalized = str(value or "").strip()
        if not normalized:
            raise ValueError("heist_name is required")
        return normalized
