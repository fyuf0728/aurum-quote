from abc import ABC, abstractmethod
from app.normalizer import NormalizedSymbol
from app.schemas import RangeLiteral, StockHistoryData, StockQuote, StockSearchItem


class DataAdapter(ABC):
    @abstractmethod
    def search(self, query: str, limit: int = 8) -> tuple[list[StockSearchItem], str, bool]:
        """Return (items, adapter_name, is_mock)."""

    @abstractmethod
    def get_quote(self, norm: NormalizedSymbol) -> tuple[StockQuote, str, bool]:
        """Return (quote, adapter_name, is_mock)."""

    @abstractmethod
    def get_history(self, norm: NormalizedSymbol, range_key: RangeLiteral) -> tuple[StockHistoryData, str, bool]:
        """Return (history_data, adapter_name, is_mock)."""
