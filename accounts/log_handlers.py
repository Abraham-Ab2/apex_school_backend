import logging


class LineCountRotatingFileHandler(logging.FileHandler):
    """
    Custom file handler previously used to clear logs once they reached 100 lines.
    The auto-clear behavior has been removed to preserve complete logs.
    """

    def emit(self, record):
        # No longer auto-clear based on line count; just write the record.
        super().emit(record)
