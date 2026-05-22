"""Google Sheets `DataStore` — production-shaped stub.

In production this swaps for `CSVDataStore` with no change to the engine.
Stubbed here because the portfolio demo runs dry — flip the `_sheet()`
calls live by installing `gspread` and providing a service-account
credentials file.

The mapping between Sheets and our models is:
  - Worksheet "teachers"   -> Teacher rows
  - Worksheet "students"   -> Student rows
  - Worksheet "classes"    -> ClassDef rows
  - Worksheet "sessions"   -> Session rows
  - Worksheet "absences"   -> Absence rows
  - Worksheet "sub_log"    -> SubstituteAttempt rows
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import (
    Absence,
    AbsenceStatus,
    ClassDef,
    Session,
    Student,
    SubstituteAttempt,
    Teacher,
)
from .base import DataStore


class SheetsDataStore(DataStore):  # pragma: no cover — live-only stub
    """Google Sheets-backed implementation. Stubbed for portfolio demo.

    Wire-up steps for production:
        1. pip install gspread google-auth
        2. Create a Google service account, share the spreadsheet with it
        3. SheetsDataStore(spreadsheet_id="...", credentials_path="sa.json")
    """

    def __init__(self, *, spreadsheet_id: str, credentials_path: Path):
        self.spreadsheet_id = spreadsheet_id
        self.credentials_path = Path(credentials_path)
        self._client = None

    def _client_or_raise(self):
        if self._client is not None:
            return self._client
        try:
            import gspread  # type: ignore
            from google.oauth2.service_account import Credentials  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "gspread + google-auth required: pip install gspread google-auth"
            ) from e
        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_file(
            str(self.credentials_path), scopes=scopes
        )
        self._client = gspread.authorize(creds).open_by_key(self.spreadsheet_id)
        return self._client

    # The interface methods are unimplemented stubs — keep the shape so a
    # reader can see exactly which sheet/operation each method touches.
    def _ni(self, method: str):
        raise NotImplementedError(
            f"SheetsDataStore.{method}: live wiring deferred. "
            f"Engine uses CSVDataStore for the portfolio demo."
        )

    def list_teachers(self) -> list[Teacher]: self._ni("list_teachers")
    def get_teacher(self, teacher_id: str) -> Optional[Teacher]: self._ni("get_teacher")
    def list_classes(self) -> list[ClassDef]: self._ni("list_classes")
    def get_class(self, class_id: str) -> Optional[ClassDef]: self._ni("get_class")
    def list_students_in_class(self, class_id: str) -> list[Student]: self._ni("list_students_in_class")
    def list_sessions(self) -> list[Session]: self._ni("list_sessions")
    def get_session(self, session_id: str) -> Optional[Session]: self._ni("get_session")
    def sessions_overlapping(self, starts_at: datetime, ends_at: datetime) -> list[Session]:
        self._ni("sessions_overlapping")
    def list_absences(self) -> list[Absence]: self._ni("list_absences")
    def get_absence(self, absence_id: str) -> Optional[Absence]: self._ni("get_absence")
    def list_attempts_for_absence(self, absence_id: str) -> list[SubstituteAttempt]:
        self._ni("list_attempts_for_absence")
    def save_absence(self, absence: Absence) -> Absence: self._ni("save_absence")
    def update_absence_status(self, absence_id: str, status: AbsenceStatus) -> None:
        self._ni("update_absence_status")
    def save_attempt(self, attempt: SubstituteAttempt) -> SubstituteAttempt:
        self._ni("save_attempt")
    def reassign_session_teacher(self, session_id: str, new_teacher_id: str) -> None:
        self._ni("reassign_session_teacher")
    def reschedule_session(self, session_id: str, new_start: datetime) -> None:
        self._ni("reschedule_session")
