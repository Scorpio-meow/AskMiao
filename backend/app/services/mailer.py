import logging
import queue
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Callable, List, Optional, Tuple
from app.core.config import settings
from app.core.email_links import EmailChange, sign_email_change, sign_registration
from app.core.limits import (
    EMAIL_LINK_VALID_MINUTES, MAX_CONCURRENT_EMAILS, MAX_USERNAME_CHARS_IN_LETTERS, MAX_WAITING_EMAILS, SMTP_TIMEOUT_SECONDS
)
from app.core.login_throttle import email_recipients
from app.core.security_logging import log_fields
from app.crud.crud_user import find_email_owner, is_email_taken
from app.models import database
logger = logging.getLogger(__name__)
Letter = Tuple[str, str]
NAME_NOTE = "引號內是申請人自己取的名稱，不是本網站的訊息。"
_waiting: "queue.Queue[Tuple[str, Callable[[], Letter]]]" = queue.Queue()
_senders: List[threading.Thread] = []
_senders_lock = threading.Lock()
def deliver(recipient: str, subject: str, text: str) -> None:
    message = EmailMessage()
    message["From"] = settings.EMAIL_FROM
    message["To"] = recipient
    message["Subject"] = subject
    message["Date"] = formatdate()
    message["Message-ID"] = make_msgid(domain=settings.EMAIL_FROM.rpartition("@")[2])
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(text, cte="base64")
    context = ssl.create_default_context()
    if settings.SMTP_SECURITY == "tls":
        server = smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS)
    with server:
        if settings.SMTP_SECURITY == "starttls":
            server.starttls(context=context)
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(message, to_addrs=[recipient])
def _smtp_code(error: Exception) -> Optional[int]:
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return next(iter(error.recipients.values()))[0]
    return getattr(error, "smtp_code", None)
def _send_waiting() -> None:
    while True:
        recipient, compose = _waiting.get()
        try:
            deliver(recipient, *compose())
        except Exception as e:
            logger.warning("信件寄送失敗 %s", log_fields(error=type(e).__name__, smtp_code=_smtp_code(e)))
        finally:
            _waiting.task_done()
def _start_senders() -> None:
    with _senders_lock:
        while len(_senders) < MAX_CONCURRENT_EMAILS:
            sender = threading.Thread(target=_send_waiting, name="email-sender", daemon=True)
            sender.start()
            _senders.append(sender)
def _enqueue(recipient: str, compose: Callable[[], Letter]) -> None:
    _waiting.put((recipient, compose))
    _start_senders()
def _enqueue_requested(purpose: str, recipient: str, compose: Callable[[], Letter]) -> None:
    if _waiting.qsize() >= MAX_WAITING_EMAILS:
        logger.warning("等待寄出的信件已達 %d 封，丟棄一封", MAX_WAITING_EMAILS)
    elif email_recipients.try_take((purpose, recipient.lower()), time.monotonic()):
        _enqueue(recipient, compose)
    else:
        logger.info("收件位址在一小時內的信件已達上限，沒有寄出")
def send_registration_letter(email: str) -> None:
    _enqueue_requested("register", email, lambda: _registration_letter(email))
def send_confirmation_letter(username: str, change: EmailChange) -> None:
    purpose = "verify_current" if change.email == change.previous else "change"
    _enqueue_requested(purpose, change.email, lambda: _confirmation_letter(username, change))
def send_changed_notice(username: str, previous_email: str) -> None:
    _enqueue(previous_email, lambda: _changed_notice(username))
def _registration_letter(email: str) -> Letter:
    with database.SessionLocal() as db:
        owner = find_email_owner(db, email)
    if owner:
        return "AskMiao：這個電子郵件已有帳號", (
            f"有人以這個電子郵件申請 AskMiao（{settings.PUBLIC_URL}）的帳號，但它已經有帳號「{owner.username}」。\n\n"
            "你可以直接用這個帳號登入。忘記密碼時，請聯絡網站管理員。\n\n"
            "如果這個帳號不是你建立的，也請聯絡網站管理員。\n"
        )
    return "AskMiao：驗證電子郵件，完成註冊", (
        f"有人以這個電子郵件申請 AskMiao（{settings.PUBLIC_URL}）的帳號。\n\n"
        f"請在 {EMAIL_LINK_VALID_MINUTES} 分鐘內開啟下面的連結，設定使用者名稱與密碼：\n"
        f"{settings.PUBLIC_URL}/register#token={sign_registration(email)}\n\n"
        "如果不是你申請的，請忽略這封信，帳號不會建立。\n"
    )
def _applicant(username: str) -> str:
    shown = username if len(username) <= MAX_USERNAME_CHARS_IN_LETTERS else f"{username[:MAX_USERNAME_CHARS_IN_LETTERS]}…"
    return f"AskMiao（{settings.PUBLIC_URL}）的帳號「{shown}」"
def _confirmation_letter(username: str, change: EmailChange) -> Letter:
    with database.SessionLocal() as db:
        taken = is_email_taken(db, change.email, except_user_id=change.user_id)
    if taken:
        return "AskMiao：有帳號想改用這個電子郵件", (
            f"{_applicant(username)}想改用這個電子郵件，"
            "但它已經屬於另一個帳號，所以沒有變更。你不需要做任何事。\n\n"
            f"{NAME_NOTE}\n"
        )
    return "AskMiao：確認電子郵件", (
        f"{_applicant(username)}申請使用這個電子郵件。{NAME_NOTE}\n\n"
        f"請在 {EMAIL_LINK_VALID_MINUTES} 分鐘內開啟下面的連結，並以這個帳號登入後確認：\n"
        f"{settings.PUBLIC_URL}/verify-email#token={sign_email_change(change)}\n\n"
        "如果你不認得這個帳號，請忽略這封信。\n"
    )
def _changed_notice(username: str) -> Letter:
    return "AskMiao：帳號的電子郵件已變更", (
        f"AskMiao（{settings.PUBLIC_URL}）的帳號「{username}」已改用另一個電子郵件。\n\n"
        "如果不是你改的，請立刻聯絡網站管理員。\n"
    )