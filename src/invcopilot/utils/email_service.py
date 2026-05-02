"""Email Service for sending professional portfolio reports."""
import smtplib
import os
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
import pandas as pd
from datetime import datetime
from jinja2 import Environment, FileSystemLoader

from invcopilot.config import settings
from invcopilot.logging import get_logger

from invcopilot.alpha.report_context import build_alpha_report_context

logger = get_logger(__name__)

class EmailService:
    """Handles email sending via SMTP or Mock Logging with Jinja2 Templating."""
    
    def __init__(self):
        self.mock_mode = settings.SMTP_MOCK_MODE
        self.server = settings.SMTP_SERVER
        self.port = settings.SMTP_PORT
        self.user = settings.SMTP_USER
        self.password = settings.SMTP_PASSWORD
        
        # Setup Jinja2 env
        # Assuming templates are at params root/templates
        base_dir = Path(__file__).resolve().parent.parent.parent.parent
        template_dir = base_dir / "templates"
        self.env = Environment(loader=FileSystemLoader(str(template_dir)))
        
    def _render_template(self, template_name: str, context: dict) -> str:
        """Render a Jinja2 template."""
        template = self.env.get_template(template_name)
        return template.render(**context)

    def send_portfolio_report(
        self, 
        to_email: str, 
        portfolio_df: pd.DataFrame, 
        meta: dict,
        pdf_bytes: bytes = None,
        pdf_filename: str = "report.pdf"
    ) -> bool:
        """
        Send the portfolio report using the 'tear sheet' HTML template.
        Uses shared context builder for consistent data.
        """
        # Build shared context
        run_id = meta.get("run_id", "unknown")
        context = build_alpha_report_context(run_id, portfolio_df, meta)
        
        # Add email-specific optional links if passed in meta (or we can inject here)
        # context["app_url"] = ...
        
        # Render
        try:
            html_content = self._render_template("email/alpha_portfolio_report.html", context)
        except Exception as e:
            logger.error(f"Template rendering failed: {e}")
            html_content = f"<html><body><h2>Report {run_id}</h2><p>Rendering failed: {str(e)}</p></body></html>"

        subject = f"Alpha Portfolio Report — {context['as_of']} — {context['benchmark_index']}"
        
        # Send
        if self.mock_mode:
            logger.info("MOCK EMAIL SENT", to=to_email, subject=subject, template="alpha_portfolio_report.html")
            return True
        
        return self._send_smtp_multipart(to_email, subject, html_content, pdf_bytes, pdf_filename)

    def _send_smtp_multipart(self, to_email: str, subject: str, html_body: str, pdf_bytes: bytes = None, pdf_name: str = None) -> bool:
        """Send multipart email with optional attachment."""
        if not self.server or not self.user:
            logger.error("SMTP Configuration Missing", server=self.server)
            return False
            
        try:
            msg = MIMEMultipart('alternative')
            msg['From'] = self.user
            msg['To'] = to_email
            msg['Subject'] = subject
            
            # Text part (fallback)
            text_part = MIMEText("Please view this email in an HTML-compatible client.", 'plain')
            html_part = MIMEText(html_body, 'html')
            
            msg.attach(text_part)
            msg.attach(html_part)
            
            # Attach PDF if provided
            if pdf_bytes:
                part = MIMEApplication(pdf_bytes, Name=pdf_name)
                part['Content-Disposition'] = f'attachment; filename="{pdf_name}"'
                msg.attach(part)
            
            with smtplib.SMTP(self.server, self.port) as server:
                server.starttls()
                server.login(self.user, self.password)
                server.send_message(msg)
                
            logger.info("Email sent successfully", to=to_email)
            return True
        except Exception as e:
            logger.error("Failed to send email", error=str(e))
            return False
