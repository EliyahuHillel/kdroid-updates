#!/usr/bin/env python3
"""
Kiydroid installers mail. Runs on GitHub Actions (every few minutes).

The panel (owner only, by the database rules) puts each e-mail in the mailQueue collection. This reads the queue with
the project's service account, sends each one from the sending Gmail account with its app password (SMTP), and
removes it. Nothing about the e-mails is printed to the (public) logs: only counts.

Secrets (repository settings -> Secrets and variables -> Actions):
  MAIL_APP_PASSWORD         the sending account's Gmail app password (16 letters)
  FIREBASE_SERVICE_ACCOUNT  the project's service account key (the whole JSON file)
"""
import html, json, os, smtplib, ssl, sys, time
from email.mime.text import MIMEText
from email.utils import formataddr
import requests
from google.oauth2 import service_account
from google.auth.transport.requests import Request

FROM_ADDR = "hebrewbookssystem@gmail.com"
FROM_NAME = "קיידרואיד מתקינים"
PANEL = "https://kiydroid.pages.dev/panel/"

sa = json.loads(os.environ["FIREBASE_SERVICE_ACCOUNT"])
PROJECT = sa["project_id"]
cred = service_account.Credentials.from_service_account_info(sa, scopes=["https://www.googleapis.com/auth/datastore"])
cred.refresh(Request())
H = {"Authorization": "Bearer " + cred.token}
DB = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"


def val(f):
    if f is None: return None
    for k in ("stringValue", "integerValue", "booleanValue", "doubleValue"):
        if k in f: return f[k]
    return None


def body(m):
    e = lambda s: html.escape(str(s or ""))
    LTR = ' dir="ltr" style="text-align:right"'
    row = lambda k, v, ltr=False: ('<tr><td style="padding:6px 0 6px 18px;color:#5b6862;white-space:nowrap">' + k + '</td>'
                                   '<td' + (LTR if ltr else '') + '>' + v + '</td></tr>')
    pw = m.get("password") or ""
    return ('<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.7;color:#191c1a;max-width:560px">'
            '<h2 style="margin:0 0 8px;font-size:20px;color:#006c51">ברוכים הבאים לקיידרואיד</h2>'
            f'<p>שלום {e(m.get("name"))},</p><p>נפתח לך חשבון מתקין במערכת הניהול של קיידרואיד. אלה פרטי הכניסה שלך:</p>'
            '<table style="border-collapse:collapse;margin:6px 0 16px">'
            + row("כניסה לפאנל", f'<a href="{PANEL}">{PANEL}</a>', True)
            + row("מייל", e(m.get("to")), True)
            + (row("סיסמה", f'<b style="letter-spacing:1px">{e(pw)}</b>', True) if pw else "")
            + (row("קוד מתקין", f'<b>{e(m.get("code"))}</b>') if m.get("code") else "")
            + '</table><p>בכניסה הראשונה עם הסיסמה הזמנית תתבקשו לבחור סיסמה משלכם. מדריך מלא נמצא בפאנל, בתפריט "מדריך".</p>'
            f'<p style="color:#5b6862;font-size:13px">{e(m.get("from") or "קיידרואיד")}</p></div>')


MY = "https://kiydroid.pages.dev/my/"
OWNER_FROM = "קיידרואיד"


def owner_body(d):
    e = lambda s: html.escape(str(s or ""))
    inst = e(d.get("installerName") or "")
    ph = e(d.get("installerPhone") or "")
    return ('<div dir="rtl" style="font-family:Arial,sans-serif;font-size:15px;line-height:1.7;color:#191c1a;max-width:560px">'
            '<h2 style="margin:0 0 8px;font-size:20px;color:#006c51">קיידרואיד הותקן במכשיר שלך</h2>'
            f'<p>שלום {e(d.get("name"))},</p>'
            '<p>במכשיר שלך הותקן סינון קיידרואיד. באזור האישי אפשר לראות את המכשיר ולנהל אותו:</p>'
            '<ul style="margin:0 0 12px;padding-inline-start:20px">'
            '<li>מצב החסימה, ההגבלות והגרסה</li>'
            '<li>נעילה ושליחת הודעה למסך המכשיר (למשל אם הוא אבד)</li>'
            '<li>זמני נעילה: עד מתי המכשיר פתוח</li>'
            '<li>מיקום המכשיר, אם האיתור פעיל בו</li></ul>'
            f'<p style="margin:16px 0"><a href="{MY}" style="background:#006c51;color:#fff;text-decoration:none;padding:10px 20px;border-radius:20px;font-weight:bold">כניסה לאזור האישי</a></p>'
            f'<p>נכנסים עם חשבון Google של המייל הזה: <span dir="ltr">{e(d.get("ownerEmail"))}</span>. אם יש כמה מכשירים על אותו מייל, רואים את כולם.</p>'
            + (f'<p style="color:#5b6862;font-size:13px">המתקין שלך: {inst}{(" · <span dir=ltr>" + ph + "</span>") if ph else ""}</p>' if inst else "")
            + '<p style="color:#5b6862;font-size:13px">לא ביקשת את זה? אפשר להתעלם מהמייל.</p></div>')


def owner_mails(s):
    """new devices since the last run: one mail to the device's owner, with the personal area link"""
    st = requests.get(DB + "/config/mailStatus", headers=H, timeout=30)
    sf = (st.json().get("fields") or {}) if st.ok else {}
    since = int(val(sf.get("ownersSince")) or 0)
    now = int(time.time() * 1000)
    if not val(sf.get("ownersAll")):
        # once: the devices installed before this mail existed get it too (from the start, 40 a run, so Gmail's
        # daily limit is never reached); devices already mailed are marked and are not mailed twice
        since = 1
        requests.patch(DB + "/config/mailStatus?updateMask.fieldPaths=ownersSince&updateMask.fieldPaths=ownersAll", headers=H,
                       json={"fields": {"ownersSince": {"integerValue": "1"}, "ownersAll": {"booleanValue": True}}}, timeout=30)
    q = {"structuredQuery": {"from": [{"collectionId": "devices"}],
         "where": {"fieldFilter": {"field": {"fieldPath": "createdAt"}, "op": "GREATER_THAN", "value": {"integerValue": str(since)}}},
         "orderBy": [{"field": {"fieldPath": "createdAt"}, "direction": "ASCENDING"}], "limit": 40}}
    r = requests.post(DB + ":runQuery", headers=H, json=q, timeout=30)
    r.raise_for_status()
    sent = failed = 0
    last = since
    for x in r.json():
        doc = x.get("document")
        if not doc: continue
        f = doc.get("fields", {})
        d = {k: val(f.get(k)) for k in ("name", "ownerEmail", "installerName", "installerPhone", "ownerMailed", "status", "createdAt")}
        last = max(last, int(d.get("createdAt") or 0))
        to = (d.get("ownerEmail") or "").strip()
        if not to or "@" not in to or d.get("ownerMailed") or d.get("status") == "released": continue
        try:
            if s is None: raise RuntimeError("no smtp")
            msg = MIMEText(owner_body(d), "html", "utf-8")
            msg["Subject"] = "קיידרואיד: האזור האישי שלך"
            msg["From"] = formataddr((OWNER_FROM, FROM_ADDR))
            msg["To"] = to
            s.sendmail(FROM_ADDR, [to], msg.as_string())
            requests.patch("https://firestore.googleapis.com/v1/" + doc["name"] + "?updateMask.fieldPaths=ownerMailed", headers=H,
                           json={"fields": {"ownerMailed": {"integerValue": str(now)}}}, timeout=30)
            sent += 1
        except Exception:
            failed += 1
    if last > since:
        requests.patch(DB + "/config/mailStatus?updateMask.fieldPaths=ownersSince", headers=H,
                       json={"fields": {"ownersSince": {"integerValue": str(last)}}}, timeout=30)
    return sent, failed


def owner_mail_on():
    r = requests.get(DB + "/config/public", headers=H, timeout=30)
    if not r.ok: return True
    feats = ((r.json().get("fields") or {}).get("features") or {}).get("mapValue", {}).get("fields", {})
    v = feats.get("ownerMail")
    return not (v and v.get("booleanValue") is False)


def main():
    r = requests.get(DB + "/mailQueue?pageSize=50", headers=H, timeout=30)
    r.raise_for_status()
    docs = r.json().get("documents", [])
    sent = failed = 0
    last_err = ""
    owners = owner_mail_on()
    osent = ofailed = 0
    if docs or owners:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=60) as s:
            s.login(FROM_ADDR, os.environ["MAIL_APP_PASSWORD"].replace(" ", ""))
            if owners:
                try: osent, ofailed = owner_mails(s)
                except Exception as ex: last_err = "owners " + type(ex).__name__
            for d in docs:
                f = d.get("fields", {})
                m = {k: val(f.get(k)) for k in ("to", "name", "password", "code", "from", "kind", "attempts")}
                try:
                    msg = MIMEText(body(m), "html", "utf-8")
                    msg["Subject"] = "פרטי הכניסה שלך לקיידרואיד"
                    msg["From"] = formataddr((FROM_NAME, FROM_ADDR))
                    msg["To"] = m["to"]
                    s.sendmail(FROM_ADDR, [m["to"]], msg.as_string())
                    requests.delete("https://firestore.googleapis.com/v1/" + d["name"], headers=H, timeout=30).raise_for_status()
                    sent += 1
                except Exception as ex:
                    failed += 1
                    last_err = type(ex).__name__
                    n = int(m.get("attempts") or 0) + 1
                    if n >= 5:
                        requests.delete("https://firestore.googleapis.com/v1/" + d["name"], headers=H, timeout=30)
                    else:
                        requests.patch("https://firestore.googleapis.com/v1/" + d["name"] + "?updateMask.fieldPaths=attempts",
                                       headers=H, json={"fields": {"attempts": {"integerValue": str(n)}}}, timeout=30)
    # a heartbeat for the panel ("connected, last run ...")
    st = {"lastRunAt": {"integerValue": str(int(time.time() * 1000))}, "sent": {"integerValue": str(sent)},
          "failed": {"integerValue": str(failed)}, "lastError": {"stringValue": last_err},
          "ownersSent": {"integerValue": str(osent)}}
    requests.patch(DB + "/config/mailStatus?" + "&".join("updateMask.fieldPaths=" + k for k in st), headers=H, json={"fields": st}, timeout=30)
    print(f"queue {len(docs)}, sent {sent}, failed {failed}; owners sent {osent}, failed {ofailed}")


if __name__ == "__main__":
    try:
        main()
    except smtplib.SMTPAuthenticationError:
        requests.patch(DB + "/config/mailStatus", headers=H, json={"fields": {"lastRunAt": {"integerValue": str(int(time.time() * 1000))},
                       "lastError": {"stringValue": "login"}}}, timeout=30)
        print("gmail login failed (app password?)"); sys.exit(1)
