"""Run from a local scheduler for a single explicitly configured planner."""
from contextlib import closing
from email.message import EmailMessage
import smtplib
import ssl

from app import clock, db, reminders
from app.config import setting


def deliver(conn, send):
    settings = db.get_settings(conn)
    sent = set(settings.get("emailed_reminders", []))
    due = reminders.due_reminders(conn, clock.local_now(settings["timezone"]))
    fresh = [r for r in due if r["key"] not in sent]
    if fresh:
        send("\n".join(r["title"] + " — " + r["message"] for r in fresh))
        db.save_setting(conn, "emailed_reminders", [r["key"] for r in due])
    return len(fresh)


def main():
    host, user, password, recipient = (setting("SEMESTERLY_" + k) for k in
                                       ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "MAIL_TO"))
    if not all((host, user, password, recipient)) or setting("SEMESTERLY_PUBLIC_ORIGIN"):
        raise SystemExit("Configure local email settings first.")
    if setting("SEMESTERLY_MAIL_PROFILE") != "default":
        raise SystemExit("Explicitly select the default local planner first.")
    if not (db.data_dir() / "semesterly.db").is_file():
        raise SystemExit("No default local planner found.")

    def send(text):
        message = EmailMessage()
        message["From"], message["To"] = user, recipient
        message["Subject"] = "Semesterly reminders"
        message.set_content(text)
        with smtplib.SMTP_SSL(host, 465, timeout=15, context=ssl.create_default_context()) as smtp:
            smtp.login(user, password)
            smtp.send_message(message)

    with closing(db.connect()) as conn:
        print(deliver(conn, send), "new reminders")


if __name__ == "__main__":
    main()
