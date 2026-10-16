from abc import ABC, abstractmethod


class ArchHeistotron(ABC):
    @abstractmethod
    async def synchronize(self) -> object:
        raise NotImplementedError
