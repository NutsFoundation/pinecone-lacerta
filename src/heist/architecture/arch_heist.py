from abc import ABC, abstractmethod


class ArchHeist(ABC):
    @classmethod
    @abstractmethod
    def heist_name(cls) -> str:
        raise NotImplementedError

    @classmethod
    def heist_code(cls) -> str:
        return cls.heist_name()
