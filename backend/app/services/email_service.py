"""
email_service.py — Production-grade email dispatch service for Vidur AI Sales OS.
Supports:
- Live SMTP dispatch with STARTTLS (port 587/25) and SMTPS/SSL (port 465)
- Support for major SMTP relays (Gmail, SendGrid, Amazon SES, Brevo, Mailgun, Postmark)
- Support for internal unauthenticated dev relays (Mailpit, MailHog, Postfix)
- Multipart MIME (Plaintext + Executive Responsive HTML)
- Database activity audit logging (ActivityLog in sales_platform.db)
- Dynamic SMTP diagnostics, connection testing, and fallback mode handling
"""

import os
import re
import ssl
import time
import uuid
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formatdate, make_msgid
from typing import Optional, Dict, Any, Tuple
from pydantic import BaseModel

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$")


class EmailDispatchResult(BaseModel):
    success: bool
    message: str
    delivery_id: str
    recipient_email: str
    timestamp: float
    mode: str  # "smtp_dispatched" | "simulated_logged" | "fallback_logged" | "failed"
    error: Optional[str] = None


class EmailService:
    _env_mtimes: Dict[str, Optional[float]] = {}
    _env_cache: Dict[str, str] = {}

    @staticmethod
    def is_valid_email(email: str) -> bool:
        """Validate recipient email format with RFC-compliant checks."""
        if not email or not isinstance(email, str):
            return False
        clean = email.strip()
        if ".." in clean or clean.startswith(".") or clean.endswith("."):
            return False
        return bool(EMAIL_REGEX.match(clean))

    @classmethod
    def _refresh_env_cache(cls) -> None:
        """Load .env files once and hot-reload into os.environ only when a file changes on disk."""
        try:
            from dotenv import dotenv_values
            cur_dir = os.path.dirname(os.path.abspath(__file__))
            backend_env = os.path.abspath(os.path.join(cur_dir, "..", "..", ".env"))
            root_env = os.path.abspath(os.path.join(cur_dir, "..", "..", "..", ".env"))

            # Lower priority first (root), higher priority second (backend)
            for env_path in (root_env, backend_env):
                exists = os.path.exists(env_path)
                mtime = os.path.getmtime(env_path) if exists else None
                prev_seen = env_path in cls._env_mtimes
                prev_mtime = cls._env_mtimes.get(env_path)

                if not prev_seen or mtime != prev_mtime:
                    cls._env_mtimes[env_path] = mtime
                    if exists:
                        parsed = {
                            k: v for k, v in dotenv_values(env_path).items()
                            if v is not None
                        }
                        cls._env_cache.update(parsed)
                        # Only overwrite os.environ when the .env file was actually edited on disk
                        if prev_seen:
                            for k, v in parsed.items():
                                os.environ[k] = v
        except Exception:
            pass

    @classmethod
    def _get_env(cls, key: str, default: str = "") -> str:
        """Return os.environ[key] if explicitly set (respecting runtime/test overrides), else cached .env."""
        if key in os.environ:
            return os.environ[key]
        return cls._env_cache.get(key, default)

    @classmethod
    def get_smtp_config(cls) -> Dict[str, Any]:
        """Fetch and normalize SMTP configuration from environment (with mtime-aware .env hot-reload)."""
        cls._refresh_env_cache()

        host = cls._get_env("SMTP_HOST").strip() or None
        port_raw = cls._get_env("SMTP_PORT").strip()
        user = cls._get_env("SMTP_USER").strip() or None
        password = cls._get_env("SMTP_PASS").strip() or None
        from_email = cls._get_env("SMTP_FROM").strip() or cls._get_env("SMTP_FROM_EMAIL").strip()
        from_name = cls._get_env("SMTP_FROM_NAME", "Vidur AI Sales").strip()
        reply_to = cls._get_env("SMTP_REPLY_TO").strip() or None
        secure_raw = cls._get_env("SMTP_SECURE").strip().lower()

        # Port parsing with fallback
        try:
            port = int(port_raw) if port_raw else (465 if secure_raw in ("ssl", "true", "1") else 587)
        except ValueError:
            port = 587

        # Determine SSL/TLS mode
        is_ssl = (port == 465) or (secure_raw in ("ssl", "true", "1"))
        use_tls = (not is_ssl) and (secure_raw not in ("none", "false", "0"))

        # Fallback from_email resolution:
        # If SMTP_FROM not explicitly provided:
        # If user contains '@', use user; otherwise use default sales@vidur.in
        if not from_email:
            if user and "@" in user:
                from_email = user
            else:
                from_email = "sales@vidur.in"

        return {
            "host": host,
            "port": port,
            "user": user,
            "pass": password,
            "from_email": from_email,
            "from_name": from_name,
            "reply_to": reply_to or from_email,
            "is_ssl": is_ssl,
            "use_tls": use_tls,
            "timeout": float(cls._get_env("SMTP_TIMEOUT", "12.0") or "12.0"),
            "require_live": cls._get_env("REQUIRE_LIVE_EMAIL").strip().lower() in ("true", "1", "yes"),
        }

    @staticmethod
    def _smtp_login(server: smtplib.SMTP, user: str, password: str) -> None:
        """
        Authenticate with the SMTP server while preserving 535 credential errors.
        Python's smtplib.login() retries subsequent AUTH methods after a 535 failure,
        causing servers like Gmail to drop the TCP socket and mask 535 as SMTPServerDisconnected.
        """
        server.ehlo_or_helo_if_needed()
        advertised = (
            server.esmtp_features.get("auth", "").split()
            if hasattr(server, "esmtp_features")
            else []
        )
        preferred = [m for m in ("CRAM-MD5", "PLAIN", "LOGIN") if m in advertised]
        if not preferred:
            server.login(user, password)
            return

        server.user, server.password = user, password
        last_auth_error: Optional[smtplib.SMTPAuthenticationError] = None
        for method in preferred:
            auth_fn = getattr(server, f"auth_{method.lower().replace('-', '_')}", None)
            if auth_fn is None:
                continue
            try:
                code, _ = server.auth(method, auth_fn, initial_response_ok=True)
                if code in (235, 503):
                    return
            except smtplib.SMTPAuthenticationError as exc:
                last_auth_error = exc
                if exc.smtp_code == 535:
                    raise exc
            except smtplib.SMTPServerDisconnected:
                if last_auth_error is not None:
                    raise last_auth_error
                raise

        if last_auth_error is not None:
            raise last_auth_error

    @classmethod
    def _open_smtp_connection(cls, config: Dict[str, Any]) -> smtplib.SMTP:
        """Open an authenticated SMTP/SMTPS connection using the normalized config."""
        host = config["host"]
        port = config["port"]
        user = config["user"]
        password = config["pass"]
        is_ssl = config["is_ssl"]
        use_tls = config["use_tls"]
        timeout = config["timeout"]

        if is_ssl:
            context = ssl.create_default_context()
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)

        try:
            server.ehlo()
            if not is_ssl and use_tls and server.has_extn("starttls"):
                context = ssl.create_default_context()
                server.starttls(context=context)
                server.ehlo()
            if user and password:
                cls._smtp_login(server, user, password)
            return server
        except Exception:
            try:
                server.close()
            except Exception:
                pass
            raise

    @staticmethod
    def _format_auth_error(host: Optional[str], user: Optional[str], err: smtplib.SMTPAuthenticationError) -> str:
        """Build a clear, actionable authentication error message."""
        base = f"SMTP Authentication failed for user '{user}': {err}"
        if host and "gmail" in host.lower() and getattr(err, "smtp_code", None) == 535:
            return (
                f"{base}. Gmail rejected SMTP_USER/SMTP_PASS — generate a valid Google App Password "
                "for this account and update SMTP_PASS in backend/.env."
            )
        return base

    @classmethod
    def generate_html_body(
        cls,
        recipient_name: str,
        company_name: str,
        subject: str,
        body_text: str,
        pitch_snippet: Optional[str] = None,
        language: str = "en",
    ) -> str:
        """
        Generate an executive, responsive HTML email template for sales pitch delivery.
        HTML-escapes all caller/lead-supplied strings to prevent HTML/XSS injection.
        """
        import html as _html

        safe_recipient_name = _html.escape(str(recipient_name or "Decision Maker"))
        safe_company_name = _html.escape(str(company_name or ""))
        safe_subject = _html.escape(str(subject or ""))

        # Escape HTML first, then convert validated http(s) URLs into safe clickable links
        def _linkify_html(escaped_text: str) -> str:
            url_re = re.compile(r'(https?://[^\s<>"\']+)')
            return url_re.sub(
                r'<a href="\1" style="color:#2563EB;font-weight:600;text-decoration:underline;" target="_blank" rel="noopener noreferrer">\1</a>',
                escaped_text,
            )

        paragraphs = [p.strip() for p in (body_text or "").split("\n\n") if p.strip()]
        paragraphs_html = "".join(
            [
                f"<p style='margin:0 0 16px 0;line-height:1.6;'>{_linkify_html(_html.escape(p)).replace(chr(10), '<br>')}</p>"
                for p in paragraphs
            ]
        )

        # If a Calendly or booking link is detected, render a high-visibility CTA button
        cta_button_block = ""
        booking_link_match = re.search(r'(https?://[^\s<>"\']*(?:calendly|/api/calendly/b/)[^\s<>"\']*)', body_text or "", re.IGNORECASE)
        if booking_link_match:
            cta_url = _html.escape(booking_link_match.group(1).rstrip(".,;)"), quote=True)
            cta_button_block = f"""
            <div style="margin:28px 0;text-align:center;">
              <a href="{cta_url}" style="background:linear-gradient(135deg,#2563EB 0%,#1D4ED8 100%);color:#FFFFFF;padding:14px 28px;border-radius:8px;font-weight:600;text-decoration:none;display:inline-block;box-shadow:0 4px 6px -1px rgba(37,99,235,0.25);font-size:15px;letter-spacing:0.2px;" target="_blank" rel="noopener noreferrer">
                📅 Pick a Time on Calendly &rarr;
              </a>
            </div>
            """

        snippet_block = ""
        if pitch_snippet and pitch_snippet.strip():
            snippet_clean = _linkify_html(_html.escape(pitch_snippet.strip())).replace(chr(10), "<br>")
            snippet_block = f"""
            <div style="margin:20px 0;padding:16px 20px;background-color:#F0F7FF;border-left:4px solid #2563EB;border-radius:6px;font-style:italic;color:#1E3A8A;font-size:14px;line-height:1.5;">
              <strong>Key Commercial Value Prop:</strong><br>
              "{snippet_clean}"
            </div>
            """

        html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_subject}</title>
</head>
<body style="margin:0;padding:0;background-color:#F4F6F9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1E293B;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#F4F6F9;padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" max-width="600" style="max-width:600px;background-color:#FFFFFF;border-radius:12px;border:1px solid #E2E8F0;box-shadow:0 4px 6px -1px rgba(0,0,0,0.05);overflow:hidden;" cellspacing="0" cellpadding="0" border="0">
          <!-- Header Banner -->
          <tr>
            <td style="padding:24px 32px;background:linear-gradient(135deg,#0F172A 0%,#1E293B 100%);color:#FFFFFF;">
              <table width="100%" cellspacing="0" cellpadding="0" border="0">
                <tr>
                  <td>
                    <span style="font-size:18px;font-weight:700;letter-spacing:-0.5px;color:#38BDF8;">VIDUR AI</span>
                    <span style="display:inline-block;margin-left:8px;font-size:11px;background:rgba(56,189,248,0.15);color:#38BDF8;padding:2px 8px;border-radius:4px;font-weight:600;text-transform:uppercase;">Sales OS</span>
                  </td>
                  <td align="right" style="font-size:12px;color:#94A3B8;">
                    {formatdate(localtime=True)}
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Main Content -->
          <tr>
            <td style="padding:32px 32px 24px 32px;font-size:15px;color:#334155;">
              {paragraphs_html}
              {cta_button_block}
              {snippet_block}
            </td>
          </tr>

          <!-- Signature Block -->
          <tr>
            <td style="padding:0 32px 32px 32px;font-size:14px;color:#475569;border-top:1px solid #F1F5F9;padding-top:20px;">
              <strong style="color:#0F172A;font-size:15px;">Vidur AI Sales Team</strong><br>
              <span style="color:#64748B;font-size:13px;">Autonomous Voice Intelligence & Workflow Dispatch</span><br>
              <a href="https://vidur.in" style="color:#2563EB;text-decoration:none;font-size:13px;">https://vidur.in</a> · 
              <a href="mailto:support@vidur.in" style="color:#2563EB;text-decoration:none;font-size:13px;">support@vidur.in</a>
            </td>
          </tr>

          <!-- Footer -->
          <tr>
            <td style="padding:16px 32px;background-color:#F8FAFC;font-size:11px;color:#94A3B8;text-align:center;border-top:1px solid #E2E8F0;">
              Sent via Vidur AI Sales Intelligence System to {safe_recipient_name} ({safe_company_name}).<br>
              Enterprise Communication Compliance & Timezone-Aware Dispatch.
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""
        return html

    @classmethod
    def send_pitch_email(
        cls,
        recipient_email: str,
        company_name: str,
        subject: str,
        body: str,
        recipient_name: Optional[str] = "Decision Maker",
        pitch_snippet: Optional[str] = None,
        language: str = "en",
        lead_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> EmailDispatchResult:
        """
        High-reliability email dispatcher.
        If SMTP credentials are configured: sends via SMTP (STARTTLS / SSL).
        If SMTP credentials are missing: runs in simulated sandbox audit mode.
        If SMTP dispatch fails: reports clear diagnostic error or falls back with auditing.
        Always logs the dispatch activity in the database.
        """
        now = time.time()
        delivery_id = f"email_{uuid.uuid4().hex[:12]}"
        clean_recipient = (
            recipient_email
            or cls._get_env("DEFAULT_DESTINATION_EMAIL").strip()
            or ""
        ).strip()
        # Strip CRLF characters from email headers to prevent SMTP header injection
        subject = re.sub(r"[\r\n]+", " ", subject or "").strip()
        if any(c in clean_recipient for c in ("\r", "\n")):
            clean_recipient = ""

        # 1. Validation
        if not cls.is_valid_email(clean_recipient):
            return EmailDispatchResult(
                success=False,
                message=f"Invalid recipient email address format: '{recipient_email}'",
                delivery_id=delivery_id,
                recipient_email=clean_recipient,
                timestamp=now,
                mode="failed",
                error="Invalid email syntax (must be a valid user@domain format).",
            )

        config = cls.get_smtp_config()
        host = config["host"]
        port = config["port"]
        user = config["user"]
        password = config["pass"]
        from_email = config["from_email"]
        from_name = config["from_name"]
        is_ssl = config["is_ssl"]
        use_tls = config["use_tls"]
        require_live = config["require_live"]

        mode = "simulated_logged"
        error_msg: Optional[str] = None

        # 2. Build MIME message (Multipart Alternative: Text + HTML)
        domain = from_email.split("@")[-1] if "@" in from_email else "vidur.ai"
        msg = MIMEMultipart("alternative")
        msg["From"] = f'"{from_name}" <{from_email}>' if from_name else from_email
        msg["To"] = clean_recipient
        msg["Subject"] = subject
        msg["Reply-To"] = config["reply_to"]
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=domain)

        # Attach Plaintext & HTML versions
        msg.attach(MIMEText(body, "plain", "utf-8"))
        html_content = cls.generate_html_body(
            recipient_name=recipient_name or "Decision Maker",
            company_name=company_name,
            subject=subject,
            body_text=body,
            pitch_snippet=pitch_snippet,
            language=language,
        )
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        # 3. Live SMTP dispatch if host is provided
        if host:
            try:
                print(f"[EMAIL] Connecting to SMTP {host}:{port} (SSL={is_ssl}, TLS={use_tls})...")
                with cls._open_smtp_connection(config) as server:
                    server.send_message(msg, from_addr=from_email, to_addrs=[clean_recipient])

                mode = "smtp_dispatched"
                print(f"[EMAIL] Live email successfully sent to {clean_recipient} via {host}:{port}")
            except smtplib.SMTPAuthenticationError as e:
                error_msg = cls._format_auth_error(host, user, e)
                print(f"[ERROR] {error_msg}")
            except smtplib.SMTPConnectError as e:
                error_msg = f"Failed to connect to SMTP host '{host}:{port}': {e}"
                print(f"[ERROR] {error_msg}")
            except smtplib.SMTPServerDisconnected as e:
                error_msg = f"SMTP server disconnected unexpectedly: {e}"
                print(f"[ERROR] {error_msg}")
            except Exception as e:
                error_msg = f"SMTP dispatch error: {str(e)}"
                print(f"[ERROR] {error_msg}")

            if error_msg:
                if require_live:
                    mode = "failed"
                    # Log audit and return failure
                    cls._log_audit(
                        recipient=clean_recipient,
                        subject=subject,
                        delivery_id=delivery_id,
                        mode=mode,
                        company_name=company_name,
                        lead_id=lead_id,
                        user_id=user_id,
                        error=error_msg,
                    )
                    return EmailDispatchResult(
                        success=False,
                        message=f"Live email dispatch failed: {error_msg}",
                        delivery_id=delivery_id,
                        recipient_email=clean_recipient,
                        timestamp=now,
                        mode=mode,
                        error=error_msg,
                    )
                else:
                    mode = "fallback_logged"
                    print(f"[WARN] SMTP delivery failed ({error_msg}), falling back to audit queue.")
        else:
            # Sandbox / Simulated Mode
            print(f"[EMAIL] (Sandbox Mode) Pitch email queued & delivered: To: {clean_recipient} | Subject: {subject} | ID: {delivery_id}")

        # 4. Record Activity in Database
        cls._log_audit(
            recipient=clean_recipient,
            subject=subject,
            delivery_id=delivery_id,
            mode=mode,
            company_name=company_name,
            lead_id=lead_id,
            user_id=user_id,
            error=error_msg,
        )

        success = mode in ("smtp_dispatched", "simulated_logged", "fallback_logged")
        if mode == "smtp_dispatched":
            friendly_msg = f"Pitch email successfully sent to {recipient_name} ({clean_recipient}) via live SMTP."
        elif mode == "fallback_logged":
            friendly_msg = f"Email recorded in audit queue. (SMTP failed: {error_msg})"
        else:
            friendly_msg = f"Pitch email successfully queued and logged for {recipient_name} ({clean_recipient}) in sandbox mode."

        return EmailDispatchResult(
            success=success,
            message=friendly_msg,
            delivery_id=delivery_id,
            recipient_email=clean_recipient,
            timestamp=now,
            mode=mode,
            error=error_msg,
        )

    @classmethod
    def test_smtp_connection(cls) -> Dict[str, Any]:
        """
        Verify SMTP credentials and connectivity without sending an email.
        Useful for configuration diagnostics and system health checks.
        """
        config = cls.get_smtp_config()
        host = config["host"]
        port = config["port"]
        user = config["user"]
        password = config["pass"]
        is_ssl = config["is_ssl"]

        if not host:
            return {
                "configured": False,
                "status": "unconfigured",
                "message": "No SMTP_HOST configured. Emails run in simulated audit mode.",
                "host": None,
                "port": port,
                "from_email": config["from_email"],
            }

        try:
            start_t = time.time()
            with cls._open_smtp_connection(config) as server:
                server.noop()

            elapsed = round((time.time() - start_t) * 1000, 1)
            return {
                "configured": True,
                "status": "connected",
                "message": f"Successfully connected to SMTP server at {host}:{port} ({elapsed}ms).",
                "host": host,
                "port": port,
                "is_ssl": is_ssl,
                "authenticated": bool(user and password),
                "from_email": config["from_email"],
                "latency_ms": elapsed,
            }
        except smtplib.SMTPAuthenticationError as e:
            auth_err = cls._format_auth_error(host, user, e)
            return {
                "configured": True,
                "status": "error",
                "message": auth_err,
                "host": host,
                "port": port,
                "is_ssl": is_ssl,
                "authenticated": False,
                "error": auth_err,
                "from_email": config["from_email"],
            }
        except Exception as e:
            return {
                "configured": True,
                "status": "error",
                "message": f"Connection failed to {host}:{port} — {str(e)}",
                "host": host,
                "port": port,
                "is_ssl": is_ssl,
                "authenticated": False,
                "error": str(e),
                "from_email": config["from_email"],
            }

    @staticmethod
    def _log_audit(
        recipient: str,
        subject: str,
        delivery_id: str,
        mode: str,
        company_name: str,
        lead_id: Optional[str] = None,
        user_id: Optional[str] = None,
        error: Optional[str] = None,
    ):
        """Persist email activity audit log into sales_platform.db."""
        try:
            from app.db.database import SessionLocal
            from app.db.models.activity_log import ActivityLog
            from app.db.models.profile import Profile
            import uuid as uuid_mod

            db = SessionLocal()
            try:
                # Find target user ID (admin or first profile)
                target_uid = None
                if user_id:
                    try:
                        target_uid = uuid_mod.UUID(str(user_id))
                    except ValueError:
                        pass

                if not target_uid:
                    prof = db.query(Profile).filter(Profile.role == "admin").first()
                    if not prof:
                        prof = db.query(Profile).first()
                    if prof:
                        target_uid = prof.id

                if target_uid:
                    log_entry = ActivityLog(
                        id=uuid_mod.uuid4(),
                        user_id=target_uid,
                        action_type="email_dispatched",
                        resource=lead_id or recipient,
                        extra_metadata={
                            "delivery_id": delivery_id,
                            "recipient": recipient,
                            "company_name": company_name,
                            "subject": subject,
                            "mode": mode,
                            "error": error,
                            "timestamp": time.time(),
                        },
                    )
                    db.add(log_entry)
                    db.commit()
            finally:
                db.close()
        except Exception as e:
            # Audit logging failure should not crash main email flow
            print(f"[WARN] Failed to write email dispatch audit log: {e}")


# Singleton instance
email_service = EmailService()
