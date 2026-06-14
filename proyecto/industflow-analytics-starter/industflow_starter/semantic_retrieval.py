"""Local semantic capability retrieval used before bounded LLM planning."""
from __future__ import annotations

import math
import re
import unicodedata
import urllib.request
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pymongo import DESCENDING
from pymongo.database import Database
from pydantic import BaseModel, Field

from .db import can_write_analytics, require_analytics_write


CONTRACT_VERSION = "semantic_capability_v1"
RESOLUTION_VERSION = "query_resolution_v2"
EXAMPLES_COLLECTION = "_mip_semantic_examples"
RESOLUTIONS_COLLECTION = "_mip_query_resolution_runs"
EMBEDDING_MODEL = "nomic-embed-text"
HIGH_CONFIDENCE = .82
MEDIUM_CONFIDENCE = .65


CAPABILITIES: tuple[dict[str, Any], ...] = (
    {"intent": "production_loss_ranking", "metric": "production_loss", "examples": (
        "where is production being lost", "largest scrap categories", "main defects and losses",
        "donde se pierde produccion", "principales mermas y defectos", "production waste",
    )},
    {"intent": "shift_performance", "metric": "shift_fulfillment", "examples": (
        "how are shifts performing", "output against shift target", "rendimiento de turnos",
        "cumplimiento de produccion por turno",
    )},
    {"intent": "step_failure_ranking", "metric": "step_failures", "examples": (
        "where do operations fail", "unsuccessful process stages", "fallos por operacion",
        "que estaciones presentan fallos",
    )},
    {"intent": "step_rework_rate", "metric": "rework_rate", "examples": (
        "where is work repeated", "second attempts by process stage", "retrabajo por operacion",
        "donde se repite trabajo",
    )},
    {"intent": "cycle_time_anomalies", "metric": "cycle_time", "examples": (
        "which operations have unstable duration", "slow process stages", "ciclos inestables",
        "operaciones con duracion anormal",
    )},
    {"intent": "first_pass_yield", "metric": "first_pass_yield", "examples": (
        "first pass yield", "right first time", "passed on the first attempt",
        "rendimiento a la primera", "correcto al primer intento", "fpy",
    )},
    {"intent": "production_output", "metric": "production_output", "examples": (
        "production output", "completed production volume", "how many products were completed",
        "volumen de produccion", "productos terminados", "produccion completada",
    )},
    {"intent": "downtime_proxy", "metric": "downtime_proxy", "examples": (
        "downtime", "production stops", "inactive production time", "tiempo de parada",
        "paradas de produccion", "inactividad de linea",
    )},
    {"intent": "incidents", "examples": (
        "operational incidents requiring attention", "incidentes operativos prioritarios",
    )},
    {"intent": "findings", "examples": (
        "open findings", "signals requiring attention", "hallazgos abiertos", "senales prioritarias",
    )},
)


def _plain(value: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", value.lower())
        if not unicodedata.combining(char)
    )


def _tokens(value: str) -> set[str]:
    return {token for token in re.findall(r"[a-z0-9]+", _plain(value)) if len(token) > 2}


def _cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    denominator = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / denominator if denominator else 0.0


def _lexical_similarity(question: str, example: str) -> float:
    left, right = _tokens(question), _tokens(example)
    if not left or not right:
        return 0.0
    overlap = len(left & right) / len(left | right)
    containment = len(left & right) / min(len(left), len(right))
    return round(overlap * .45 + containment * .55, 6)


def ollama_embedding(text: str, base_url: str, timeout: float = 2.0) -> list[float] | None:
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/embed",
        data=json.dumps({"model": EMBEDDING_MODEL, "input": text}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode())
        embeddings = payload.get("embeddings") or []
        return embeddings[0] if embeddings else None
    except Exception:
        return None


def ollama_embeddings(texts: list[str], base_url: str, timeout: float = 30.0) -> list[list[float]]:
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/embed",
        data=json.dumps({"model": EMBEDDING_MODEL, "input": texts}).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode()).get("embeddings") or []
    except Exception:
        return []


@dataclass(frozen=True)
class SemanticMatch:
    intent: str
    metric: str | None
    confidence: float
    source: str
    example: str


class QueryResolution(BaseModel):
    contract_version: str = RESOLUTION_VERSION
    intent: str
    confidence: float = Field(ge=0, le=1)
    source: str
    entities: dict[str, Any] = Field(default_factory=dict)
    clarification_needed: bool = False
    clarification_question: str | None = None
    proposed_plans: list[dict[str, Any]] = Field(default_factory=list, max_length=3)


class SemanticCapabilityService:
    def __init__(self, db: Database, base_url: str):
        self.db = db
        self.base_url = base_url
        if can_write_analytics(db):
            self.db[EXAMPLES_COLLECTION].create_index([("intent", 1), ("example", 1)], unique=True)
            self.db[RESOLUTIONS_COLLECTION].create_index([("createdAt", DESCENDING)])

    def seed(self, include_embeddings: bool = True) -> dict[str, Any]:
        require_analytics_write(self.db, "semantic preparation")
        flattened = [
            (capability, example)
            for capability in CAPABILITIES for example in capability["examples"]
        ]
        vectors = (
            ollama_embeddings([example for _, example in flattened], self.base_url)
            if include_embeddings else []
        )
        embedded = 0
        for index, (capability, example) in enumerate(flattened):
                document = {
                    "contractVersion": CONTRACT_VERSION,
                    "intent": capability["intent"],
                    "metric": capability.get("metric"),
                    "example": example,
                    "tokens": sorted(_tokens(example)),
                    "updatedAt": datetime.now(timezone.utc),
                }
                if include_embeddings and index < len(vectors):
                    embedding = vectors[index]
                    if embedding:
                        document["embedding"] = embedding
                        document["embeddingModel"] = EMBEDDING_MODEL
                        embedded += 1
                self.db[EXAMPLES_COLLECTION].update_one(
                    {"intent": capability["intent"], "example": example},
                    {"$set": document}, upsert=True,
                )
        return {"examples": self.db[EXAMPLES_COLLECTION].count_documents({}), "embedded": embedded}

    def status(self) -> dict[str, Any]:
        examples = self.db[EXAMPLES_COLLECTION].count_documents({})
        embedded = self.db[EXAMPLES_COLLECTION].count_documents({
            "embeddingModel": EMBEDDING_MODEL, "embedding": {"$exists": True},
        })
        return {
            "contractVersion": CONTRACT_VERSION,
            "database": self.db.name,
            "model": EMBEDDING_MODEL,
            "examples": examples,
            "embedded": embedded,
            "prepared": examples > 0,
            "fullyEmbedded": examples > 0 and examples == embedded,
        }

    def capabilities(self) -> list[dict[str, Any]]:
        return [
            {
                "contractVersion": CONTRACT_VERSION,
                "intent": item["intent"],
                "metric": item.get("metric"),
                "examples": list(item["examples"]),
            }
            for item in CAPABILITIES
        ]

    def search(self, question: str, limit: int = 5, persist: bool = False) -> list[dict[str, Any]]:
        if not 1 <= limit <= 10:
            raise ValueError("limit must be between 1 and 10")
        if self.db[EXAMPLES_COLLECTION].count_documents({}) == 0:
            if can_write_analytics(self.db):
                self.seed(include_embeddings=True)
            else:
                scored = [
                    {
                        "intent": capability["intent"],
                        "metric": capability.get("metric"),
                        "confidence": _lexical_similarity(question, example),
                        "source": "lexical",
                        "example": example,
                    }
                    for capability in CAPABILITIES for example in capability["examples"]
                ]
                scored.sort(key=lambda item: (-item["confidence"], item["intent"], item["example"]))
                return scored[:limit]
        query_embedding = ollama_embedding(question, self.base_url)
        scored = []
        for item in self.db[EXAMPLES_COLLECTION].find({}):
            embedding_score = _cosine(query_embedding or [], item.get("embedding", []))
            lexical_score = _lexical_similarity(question, item["example"])
            score = embedding_score if embedding_score else lexical_score
            source = "embedding" if embedding_score else "lexical"
            scored.append({
                "intent": item["intent"], "metric": item.get("metric"),
                "confidence": round(float(score), 6), "source": source,
                "example": item["example"],
            })
        scored.sort(key=lambda item: (-item["confidence"], item["intent"], item["example"]))
        results = scored[:limit]
        if persist and can_write_analytics(self.db):
            self.db[RESOLUTIONS_COLLECTION].insert_one({
                "contractVersion": RESOLUTION_VERSION, "question": question,
                "matches": results, "createdAt": datetime.now(timezone.utc),
            })
        return results

    def best(self, question: str) -> SemanticMatch | None:
        matches = self.search(question, limit=5, persist=True)
        if not matches:
            return None
        best = matches[0]
        return SemanticMatch(**best)
