"""Unit tests for Multichannel Delivery Router."""
import pytest
from agents.translation.delivery_router import DeliveryRouter


@pytest.fixture
def router():
    return DeliveryRouter()


@pytest.fixture
def narrative():
    return {
        "title": "NIFTY Bull Call Spread",
        "summary": "Bullish bias, trending regime",
        "body": "Strategy details here",
        "actions": ["Monitor regime", "Check spread"],
    }


class TestChannelRouting:

    def test_trader_gets_dashboard_and_push(self, router, narrative):
        plan = router.route(narrative, "normal", "trader")
        channels = {a.channel for a in plan.actions}
        assert "dashboard" in channels
        assert "push" in channels

    def test_executive_gets_email_and_pdf(self, router, narrative):
        plan = router.route(narrative, "normal", "executive")
        channels = {a.channel for a in plan.actions}
        assert "email" in channels
        assert "pdf" in channels

    def test_risk_manager_gets_three_channels(self, router, narrative):
        plan = router.route(narrative, "normal", "risk_manager")
        assert plan.channel_count >= 3


class TestPriorityEscalation:

    def test_critical_adds_push(self, router, narrative):
        plan = router.route(narrative, "critical", "executive")
        channels = {a.channel for a in plan.actions}
        assert "push" in channels  # not normally for exec, but critical adds it

    def test_high_adds_push(self, router, narrative):
        plan = router.route(narrative, "high", "executive")
        channels = {a.channel for a in plan.actions}
        assert "push" in channels


class TestPayloadFormatting:

    def test_push_truncated(self, router, narrative):
        plan = router.route(narrative, "normal", "trader")
        push = next(a for a in plan.actions if a.channel == "push")
        assert len(push.payload["title"]) <= 60
        assert len(push.payload["body"]) <= 120

    def test_email_has_html(self, router, narrative):
        plan = router.route(narrative, "normal", "executive")
        email = next(a for a in plan.actions if a.channel == "email")
        assert "<h2>" in email.payload["html_body"]

    def test_pdf_has_sections(self, router, narrative):
        plan = router.route(narrative, "normal", "risk_manager")
        pdf = next(a for a in plan.actions if a.channel == "pdf")
        assert len(pdf.payload["sections"]) >= 2

    def test_dashboard_has_widget_type(self, router, narrative):
        plan = router.route(narrative, "normal", "trader")
        dash = next(a for a in plan.actions if a.channel == "dashboard")
        assert dash.payload["widget_type"] == "narrative_card"
