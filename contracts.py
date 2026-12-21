"""Public response shapes. Only order-scoped, customer-safe facts enter a snapshot."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict
    request_id: str


class Problem(BaseModel):
    error: ErrorDetail


class Health(BaseModel):
    worker: bool
    failed_jobs: int


class Actor(BaseModel):
    id: str
    token: str


class Rider(Actor):
    capacity: int


class ActorGroup(BaseModel):
    customers: list[Actor]
    restaurants: list[Actor]
    riders: list[Rider]


class Point(BaseModel):
    lat: float
    lng: float


class Location(Point):
    seen: datetime


class Summary(BaseModel):
    id: str
    status: Literal[
        "PLACED", "ACCEPTED", "READY", "PICKED_UP", "DELIVERED", "CANCELLED"
    ]
    total: int
    paid: bool
    rider_id: str | None


class Snapshot(Summary):
    changed: datetime
    location: Location | None
    eta_seconds: int | None
    batch: bool
    stale: bool
    stop: int | None = None


class Paid(BaseModel):
    paid: bool


class Ping(BaseModel):
    ok: bool
    seen: datetime


class Offer(BaseModel):
    offer_id: str
    order_id: str
    deadline: datetime


class Offers(BaseModel):
    offers: list[Offer]


class Stop(BaseModel):
    order_id: str
    restaurant_id: str
    dropoff: Point
    batch: bool
    stop: int
    batch_stop: int | None
    status: str
    eta_seconds: int | None


class Route(BaseModel):
    stops: list[Stop]


class Event(BaseModel):
    kind: str
    at: datetime


Reason = Literal[
    "UNKNOWN",
    "NO_ELIGIBLE_RIDER",
    "PREPARATION_OVERDUE",
    "OFFER_TIMEOUT",
    "STALE_LOCATION",
]


class Evidence(BaseModel):
    snapshot: Snapshot
    as_of: datetime
    reason: Reason
    timeline: list[Event]


class Reply(BaseModel):
    answer: str
    snapshot: Snapshot
    as_of: datetime
    reason: Reason | None = None
    timeline: list[Event] | None = None
    mode: Literal["local", "model", "fallback"]
    requested_tools: list[str]
    selected_tools: list[str]


class Delays(BaseModel):
    counts: dict[str, int]
    orders: list[Evidence]
    total: int
    offset: int
    limit: int
    next_offset: int | None
    count_scope: Literal["page"]


class Metrics(BaseModel):
    stale: int
    inconsistent_claims: int
    failed_jobs: int
    backlog: int
    expired: int
    oldest_due_seconds: float | None
    offer_p95_seconds: float | None
    pool_wait_ms: int
    pool_available: int
    active_streams: int


FRAME = (
    "id: 5c9e584ec8331bd13a07\nevent: snapshot\n"
    'data: {"id":"example","status":"PLACED","total":250,"paid":false,'
    '"rider_id":null,"changed":"2026-12-21T12:00:00+00:00",'
    '"location":null,"eta_seconds":null,"batch":false,"stale":false}\n\n'
)
