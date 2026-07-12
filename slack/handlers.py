"""
handlers.py — Slack Bolt app
Handles @MetricIQ mentions and /metriciq slash commands.

Run with:
    python slack/handlers.py
"""

import sys
import os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from dotenv import load_dotenv
import httpx

load_dotenv()

app = App(token=os.environ["SLACK_BOT_TOKEN"])
API_BASE = "http://localhost:8000"


def query_metriciq(question: str) -> dict:
    """Call the FastAPI backend."""
    with httpx.Client(timeout=30) as client:
        resp = client.post(f"{API_BASE}/query", json={"question": question})
        resp.raise_for_status()
        return resp.json()


def build_slack_blocks(question: str, result: dict) -> list:
    """Format the MetricIQ response as Slack blocks."""
    confidence = result["confidence"]
    conf_emoji = {"High": "🟢", "Medium": "🟡", "Low": "🔴"}.get(confidence, "⚪")

    sources_text = "\n".join(f"• {s}" for s in result["sources"])

    blocks = [
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Question:* {question}",
            },
        },
        {"type": "divider"},
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": result["answer"],
            },
        },
        {"type": "divider"},
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"{conf_emoji} *Confidence: {confidence}*   |   *Sources:*\n{sources_text}",
                }
            ],
        },
    ]

    # Add disclaimer for low confidence
    if confidence == "Low":
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": "⚠️ _Low confidence — I recommend verifying this with the analytics team or checking the metric catalog directly._",
            },
        })

    return blocks


def respond_to_question(question: str, say, thread_ts=None):
    """Core handler: retrieve → answer → format → reply."""
    # Send a "thinking" message immediately so Slack doesn't time out
    say(text="🔍 Searching the knowledge base...", thread_ts=thread_ts)

    try:
        result = query_metriciq(question)
        say(
            blocks=build_slack_blocks(question, result),
            text=result["answer"],  # fallback for notifications
            thread_ts=thread_ts,
        )
    except Exception as e:
        say(
            text=f"⚠️ MetricIQ ran into an issue: `{str(e)}`\nPlease try again or ping the analytics team.",
            thread_ts=thread_ts,
        )


# ── Event handlers ─────────────────────────────────────────────────────────────

@app.event("app_mention")
def handle_mention(event, say):
    """Triggered when someone @MetricIQ in any channel."""
    question = event["text"]
    # Strip the bot mention from the message
    for word in question.split():
        if word.startswith("<@"):
            question = question.replace(word, "").strip()
            break

    if not question:
        say(text="Hi! Ask me anything about your metrics. Try: `@MetricIQ what does activation rate mean?`",
            thread_ts=event.get("ts"))
        return

    respond_to_question(question, say, thread_ts=event.get("ts"))


@app.command("/metriciq")
def handle_command(ack, body, say):
    """Triggered by /metriciq <question>."""
    ack()
    question = body.get("text", "").strip()

    if not question:
        say(text="Usage: `/metriciq <your question>`\nExample: `/metriciq why is MRR down this month?`")
        return

    respond_to_question(question, say)


# ── Start ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    handler = SocketModeHandler(app, os.environ["SLACK_APP_TOKEN"])
    print("⚡ MetricIQ Slack bot is running...")
    handler.start()
