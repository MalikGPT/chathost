"""Platforms with no usable public/official chat interface: SOOP, Nimo TV, Instagram.
They run as *external collector* adapters: an authorised collector you run (or a Meta webhook) POSTs messages to
POST /api/ingest/<platform> (Bearer MALIKCHAT_INGEST_TOKEN or API token). No fake data is ever generated here."""
import asyncio
from .base import Adapter

class ExternalAdapter(Adapter):
    status_label = "requires_external_adapter"
    waiting_note = "waiting for an external collector to POST messages"
    fields = [{"key": "channel", "label": "Channel / account (for your reference)"}]
    async def run(self):
        self.state, self.error = "waiting_collector", self.waiting_note
        while True:
            await asyncio.sleep(3600)
    def ingest(self, **msg):
        if self.state in ("waiting_collector", "connecting", "connected"): self.state, self.error = "connected", ""
        self.push(**msg)

class SoopAdapter(ExternalAdapter):
    platform = "soop"
    notes = ("SOOP (formerly AfreecaTV) has no documented public chat API that I could verify, and its chat protocol is undocumented, so no direct "
             "connector is shipped (guessing at private endpoints could break platform terms). Region/login restrictions apply. "
             "Feed it through POST /api/ingest/soop from an authorised collector; see docs/INGEST.md.")

class NimoAdapter(ExternalAdapter):
    platform = "nimo"
    notes = ("Nimo TV exposes no documented public chat API that I could verify, so no direct connector is shipped. "
             "Feed it through POST /api/ingest/nimo from an authorised collector; see docs/INGEST.md.")

class InstagramAdapter(ExternalAdapter):
    platform = "instagram"
    status_label = "requires_permissions"
    waiting_note = "waiting for Instagram live_comments webhook events or an external collector"
    notes = ("Instagram LIVE comments are available only to Instagram professional (Business/Creator) accounts through a Meta app with Instagram "
             "API permissions that pass Meta App Review (including the live_comments webhook field). Configure the webhook URL "
             "/webhooks/instagram with your verify token and app secret. Not connected until real comments are received. "
             "Payload parsing is written from memory of Meta's docs and is unverified.")
    fields = [{"key": "channel", "label": "Instagram account (reference)"},
              {"key": "verify_token", "label": "Webhook verify token", "secret": True},
              {"key": "app_secret", "label": "Meta app secret", "secret": True}]
