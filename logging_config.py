# logging_config.py
import logging
import os
import sys
from collections import deque
from datetime import datetime

from config import WIB

# Buat folder logs jika belum ada
LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

# Nama file log berdasarkan tanggal (WIB)
LOG_FILE = f"{LOG_DIR}/pipeline_{datetime.now(WIB).strftime('%Y%m%d')}.log"
AUDIT_FILE = f"{LOG_DIR}/audit_{datetime.now(WIB).strftime('%Y%m%d')}.log"  # TAMBAHKAN

class _DailyFileHandler(logging.FileHandler):
    """FileHandler that rolls to a new dated file at WIB midnight.

    LOG_FILE/AUDIT_FILE were computed once at import, so a process
    running across midnight kept appending to yesterday's file
    forever. The date is checked on every emit (cheap string
    compare) and the stream is reopened when it changes.

    Rollover open-failure (round 11 B-R11-1): the new file is
    opened BEFORE the old stream closes and the date advances
    only on success, so a failure (permissions, a directory in
    the way, disk full) never raises into the caller, the record
    still lands in yesterday's file, and the next emit retries —
    once the obstacle clears, logging moves to the new day
    instead of losing the whole day. If no stream is usable at
    all, records buffer in memory (bounded) and flush on the
    next successful open. The log path is opened O_NOFOLLOW so a
    planted symlink cannot redirect the log (round 11 LOW)."""

    _BUFFER_MAX = 1000

    def __init__(self, prefix):
        self._prefix = prefix
        self._date = datetime.now(WIB).strftime('%Y%m%d')
        self._buffer = deque(maxlen=self._BUFFER_MAX)
        self._write_failed = None
        # delay=True: construction must not raise when the file
        # cannot be opened yet; emit buffers/retries instead.
        super().__init__(self._path(), encoding='utf-8', delay=True)
        try:
            self.stream = self._open()
        except Exception:
            self.stream = None

    def _path(self):
        return f"{LOG_DIR}/{self._prefix}_{self._date}.log"

    def _open(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        fd = os.open(self.baseFilename,
                     os.O_CREAT | os.O_WRONLY | os.O_APPEND
                     | os.O_NOFOLLOW, 0o644)
        return os.fdopen(fd, 'a', encoding=self.encoding or 'utf-8')

    def _try_rollover(self, today):
        """Open today's file; on success swap streams and advance
        the date. Returns True when the handler is on `today`."""
        old_date, old_stream = self._date, self.stream
        old_name = self.baseFilename
        self._date = today
        self.baseFilename = os.path.abspath(self._path())
        try:
            new_stream = self._open()
        except Exception:
            # Stay on yesterday: date/stream/name unchanged, the
            # caller writes to the old stream, next emit retries.
            self._date, self.baseFilename = old_date, old_name
            self.stream = old_stream
            return False
        self.stream = new_stream
        if old_stream:
            try:
                old_stream.close()
            except Exception:
                pass
        return True

    def handleError(self, record):
        # StreamHandler.emit swallows write errors into here.
        # Remember OSError failures so emit can buffer the record
        # and reopen on the next call; never raise, never spam
        # stderr from inside a logging call.
        if isinstance(sys.exc_info()[1], OSError):
            self._write_failed = record

    def _emit_one(self, record):
        """Write one record; False when the write failed (record
        not persisted, stream dropped for reopen)."""
        self._write_failed = None
        super().emit(record)
        if self._write_failed is record:
            self._write_failed = None
            try:
                if self.stream:
                    self.stream.close()
            except Exception:
                pass
            self.stream = None
            return False
        return True

    def emit(self, record):
        # Whole emit under the handler lock (re-entrant): the
        # rollover check/swap and the write are one unit, so
        # concurrent emitters cannot race the stream swap (LOW).
        self.acquire()
        try:
            today = datetime.now(WIB).strftime('%Y%m%d')
            if today != self._date:
                self._try_rollover(today)
            if self.stream is None:
                # No usable stream (initial open failed): retry
                # the open; buffer until it succeeds.
                try:
                    self.stream = self._open()
                except Exception:
                    self._buffer.append(record)
                    return
            # Flush anything buffered while no stream was usable.
            while self._buffer:
                if not self._emit_one(self._buffer[0]):
                    break
                self._buffer.popleft()
            if self.stream is None:
                # Buffer flush broke the stream again; keep this
                # record for the next successful open.
                self._buffer.append(record)
                return
            if not self._emit_one(record):
                # Write failed mid-stream (disk full, fd closed
                # under us): buffer and retry on the next emit
                # instead of raising into the caller.
                self._buffer.append(record)
        finally:
            self.release()


# Format log
LOG_FORMAT = '%(asctime)s | %(levelname)-8s | %(name)s | %(message)s'
AUDIT_FORMAT = '%(asctime)s | %(message)s'  # Format sederhana untuk audit
DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

# Flag untuk inisialisasi
_logging_initialized = False
_audit_logger = None


def setup_logging(level=logging.INFO):
    """Setup logging to file and console"""
    global _logging_initialized
    
    if _logging_initialized:
        return logging.getLogger()
    
    # Konfigurasi root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    
    # Handler untuk file pipeline
    file_handler = _DailyFileHandler('pipeline')
    file_handler.setFormatter(logging.Formatter(LOG_FORMAT, DATE_FORMAT))
    root_logger.addHandler(file_handler)
    
    # Handler untuk console (tetap pakai print untuk user)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter('%(message)s'))
    root_logger.addHandler(console_handler)
    
    # Log awal
    root_logger.info("=" * 60)
    root_logger.info(f"Pipeline started at {datetime.now(WIB).strftime('%Y-%m-%d %H:%M:%S')} WIB")
    root_logger.info("=" * 60)
    
    _logging_initialized = True
    return root_logger


def get_logger(name):
    """Get logger for specific module"""
    if not _logging_initialized:
        setup_logging()
    return logging.getLogger(name)


def get_audit_logger():
    """Get audit logger for post tracking (separate file)"""
    global _audit_logger
    
    if _audit_logger is None:
        _audit_logger = logging.getLogger('audit')
        _audit_logger.setLevel(logging.INFO)
        
        # Handler untuk file audit terpisah
        audit_handler = _DailyFileHandler('audit')
        audit_handler.setFormatter(logging.Formatter(AUDIT_FORMAT, DATE_FORMAT))
        _audit_logger.addHandler(audit_handler)
        
        # Jangan propagasi ke root logger
        _audit_logger.propagate = False
    
    return _audit_logger


def log_audit(event_type: str, data: dict):
    """Helper untuk log audit dengan format terstruktur"""
    audit = get_audit_logger()
    
    # Format: TIMESTAMP|event_type|field1=value1|field2=value2
    parts = [event_type]
    for key, value in data.items():
        parts.append(f"{key}={value}")
    
    audit.info("|".join(parts))


