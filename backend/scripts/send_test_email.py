import argparse
import os
import sys
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, backend_dir)
from app.core.config import settings
from app.services.mailer import deliver
def main() -> int:
    parser = argparse.ArgumentParser(description="寄一封測試信，確認寄信設定")
    parser.add_argument("recipient", help="收件位址")
    args = parser.parse_args()
    if not settings.EMAIL_ENABLED:
        print("目前是 EMAIL_ENABLED=false，沒有啟用寄信", file=sys.stderr)
        return 1
    try:
        deliver(args.recipient, "AskMiao：測試信", f"這是 AskMiao（{settings.PUBLIC_URL}）的測試信，收到代表寄信設定正確。\n")
    except Exception as e:
        print(f"寄送失敗：{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(f"郵件伺服器 {settings.SMTP_HOST}:{settings.SMTP_PORT} 已接受這封信，請到 {args.recipient} 的收件匣確認")
    return 0
if __name__ == "__main__":
    sys.exit(main())