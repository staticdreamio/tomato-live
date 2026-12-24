import os
import json
import httpx
import re
import math
from collections import Counter
from datetime import datetime


# Small multinomial Naive Bayes router. Labels choose read tools only.
def words(text):
    return re.findall("[a-z]+", text.lower())


training = {
    "track": "where is my order track the rider show location where is my food current delivery status how far away is the driver what is my eta when will it arrive show me the map",
    "delay": "why is my delivery late why is the order delayed what caused this delay taking so long still waiting stuck running behind overdue why no rider yet late again what happened delayed overdue slow slowing supposed waiting stuck hasn't arrived behind",
}
counts = {label: Counter(words(examples)) for label, examples in training.items()}
vocabulary = set().union(*counts.values())


# Word order matters for an estimate that has already passed. A question
# about the expected time alone is just a request for tracking.
delay_cues = re.compile(
    r"\b(?:slow(?:ing|ed)?(?: things)? down|running behind|still no sign|"
    r"what(?:'s| is) keeping|(?:eta|time|window) (?:has |is )?(?:already )?(?:passed|past|over)|"
    r"(?:should|supposed to|meant to|due to) (?:have )?(?:be|arrive|arrived|been).{0,40}(?:by now|ago)|"
    r"(?:hasn.t|haven.t|not) (?:yet )?(?:arrived|received|delivered|here)|"
    r"taking .{0,48}so long|been waiting|still waiting|past (?:the |my )?(?:eta|delivery time))\b",
    re.I,
)


def local_tools(question):
    features = [word for word in words(question) if word in vocabulary]

    def score(label):
        freq = counts[label]
        return sum(
            math.log((freq[word] + 1) / (freq.total() + len(vocabulary)))
            for word in features
        )

    calls = ["get_order"]
    delay_phrase = re.search(
        r"\b(hold[ -]?up|holding (?:up|things up)|reason for (?:the |my )?wait|what.s the wait|taking forever|taking so long|why (?:am i |are we )?still waiting)\b",
        question.lower(),
    )
    if (
        delay_cues.search(question)
        or delay_phrase
        or score("delay") > score("track")
        or set(features).intersection({"late", "delay", "delayed", "overdue"})
    ):
        calls.extend(["get_delay", "get_timeline"])
    return calls


def timestamp(value):
    """Use the same ISO 8601 instant as the serialized snapshot and timeline."""
    if isinstance(value, datetime):
        return value.isoformat().replace("+00:00", "Z")
    return value


def answer(question, facts):
    tools = {
        "get_order": lambda: facts["snapshot"],
        "get_timeline": lambda: facts["timeline"],
        "get_delay": lambda: facts["reason"],
    }
    mode = "fallback"
    calls = []
    if os.getenv("MODEL_ENABLED") == "1":
        try:
            response = httpx.post(
                os.getenv("MODEL_URL", "https://api.openai.com/v1/chat/completions"),
                headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
                timeout=6,
                json={
                    "model": os.getenv("MODEL", "gpt-4.1-mini"),
                    "messages": [
                        {
                            "role": "system",
                            "content": "Select read tools for this order only. Always call get_order for location. For delays call get_delay and get_timeline.",
                        },
                        {"role": "user", "content": question},
                    ],
                    "tool_choice": "required",
                    "tools": [
                        {
                            "type": "function",
                            "function": {
                                "name": name,
                                "parameters": {
                                    "type": "object",
                                    "properties": {},
                                    "additionalProperties": False,
                                },
                            },
                        }
                        for name in tools
                    ],
                },
            )
            response.raise_for_status()
            selected = response.json()["choices"][0]["message"]["tool_calls"]
            for item in selected:
                f = item["function"]
                if f["name"] not in tools or json.loads(f["arguments"]) != {}:
                    raise ValueError()
                calls.append(f["name"])
            if calls:
                mode = "model"
        except (httpx.HTTPError, KeyError, ValueError, IndexError, TypeError):
            calls = []
    requested = calls.copy()
    if not calls:
        calls = local_tools(question)
        if os.getenv("MODEL_ENABLED") != "1":
            mode = "local"
    executed = ["get_order"]
    if {"get_delay", "get_timeline"}.intersection(calls + local_tools(question)):
        executed.extend(["get_delay", "get_timeline"])
    results = {name: tools[name]() for name in executed}
    diagnostics = dict(
        mode=mode,
        requested_tools=requested,
        selected_tools=executed,
        as_of=facts.get("as_of"),
    )
    s = results["get_order"]
    msg = "Order status is " + s["status"] + ". "
    if s["stale"]:
        msg += "Rider location is stale. "
        if s["location"] and s["location"].get("seen"):
            msg += f"Last rider update at {timestamp(s['location']['seen'])}. "
    elif s["location"]:
        msg += f"Rider at {s['location']['lat']:.5f}, {s['location']['lng']:.5f}. "
    msg += (
        f"Estimated seconds remaining {s['eta_seconds']}. "
        if s["eta_seconds"] is not None
        else "ETA unavailable. "
    )
    if "get_delay" not in results:
        return dict(answer=msg.strip(), snapshot=s, **diagnostics)
    reasons = {
        "UNKNOWN": "No verified delay cause.",
        "STALE_LOCATION": "",
        "NO_ELIGIBLE_RIDER": "No eligible rider on the last search.",
        "OFFER_TIMEOUT": "A rider offer expired.",
        "PREPARATION_OVERDUE": "Preparation exceeded 15 minutes.",
    }
    reason = results["get_delay"]
    if reason not in reasons:
        reason = "UNKNOWN"
    timeline = results["get_timeline"]
    prior = next((e for e in timeline if e["kind"] == "expired"), None)
    if reason == "OFFER_TIMEOUT" and prior:
        msg += f"A rider offer expired at {timestamp(prior['at'])}."
    else:
        msg += reasons[reason]
        if timeline and reason in ("NO_ELIGIBLE_RIDER", "PREPARATION_OVERDUE"):
            msg += f" Latest event at {timestamp(timeline[0]['at'])}."
        if prior:
            msg = msg.rstrip() + f" Earlier offer expired at {timestamp(prior['at'])}."
    return dict(
        answer=msg.strip(), snapshot=s, reason=reason, timeline=timeline, **diagnostics
    )
