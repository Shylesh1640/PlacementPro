"""Send one real test email with the settings in .env, before turning notifications on.

    npm run test:email -- someone@example.com

Prints the exact reason when it fails (for Gmail: a wrong App Password is the usual one).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import config  # noqa: E402,F401  (loads .env)
from backend.services import delivery  # noqa: E402


def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: npm run test:email -- recipient@example.com")
    cfg = delivery.email_config()
    if not cfg:
        raise SystemExit("Email is not configured: set SMTP_HOST, SMTP_USER and SMTP_PASSWORD in .env.")
    print(f"Sending from {cfg['user']} via {cfg['host']}:{cfg['port']} ({cfg['security']}) to {sys.argv[1]} ...")
    try:
        delivery.send_test("email", sys.argv[1])
    except delivery.DeliveryError as exc:
        raise SystemExit(f"FAILED: {exc}")
    print("Sent. Check the inbox (and spam). Then switch email on in Admin > Settings.")


if __name__ == "__main__":
    main()
