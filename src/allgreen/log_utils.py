"""JSON log formatter that compresses each record via LogCompressor before writing."""
from src.mybootstrap_core_itskovichanton.logger import LogCompressor, SimpleJsonFormatter


class CompressedLogFormatter(SimpleJsonFormatter):
    """JSON formatter: preprocess_log_record calls compressor.compress_entry(logger name, record)."""

    def __init__(self, *args, name, compressor: LogCompressor = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._compressor = compressor
        self._name = name

    def preprocess_log_record(self, log_record):
        """Shrinks record fields (BLOB, long SQL/HTTP) before JSON serialization."""
        self._compressor.compress_entry(self._name, log_record)