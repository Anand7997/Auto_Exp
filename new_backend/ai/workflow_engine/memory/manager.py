"""
Advanced Memory & State Management
====================================

Provides multi-tier memory for AI workflows:
- **Short-term memory**: In-process dict with TTL for current session
- **Long-term memory**: Persistent storage across sessions
- **Semantic cache**: Content-addressable cache with similarity matching
- **Knowledge graph**: Entity-relationship store for cross-workflow context
- **Conversation history compression**: Summarize long histories to save tokens
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class MemoryEntry:
    """A single entry in the memory store."""
    key: str = ""
    value: Any = None
    created_at: float = 0.0
    accessed_at: float = 0.0
    ttl_seconds: float = 3600.0
    access_count: int = 0
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_expired(self) -> bool:
        if self.ttl_seconds <= 0:
            return False  # No expiry
        return (time.time() - self.created_at) > self.ttl_seconds

    def touch(self) -> None:
        self.accessed_at = time.time()
        self.access_count += 1


@dataclass
class KnowledgeNode:
    """A node in the knowledge graph."""
    id: str = ""
    entity_type: str = ""  # workflow | model | domain | concept | error_pattern
    name: str = ""
    properties: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""


@dataclass
class KnowledgeEdge:
    """An edge in the knowledge graph."""
    source_id: str = ""
    target_id: str = ""
    relationship: str = ""  # uses | produces | depends_on | similar_to | caused_by
    weight: float = 1.0
    properties: dict[str, Any] = field(default_factory=dict)


class MemoryManager:
    """
    Multi-tier memory system for AI workflow state management.

    Tiers:
    1. Short-term: Fast in-memory dict with TTL (session-scoped)
    2. Long-term: Persistent dict (survives restarts via serialization)
    3. Semantic cache: Content-hash based cache for AI responses
    4. Knowledge graph: Entity-relationship graph for cross-workflow context
    """

    def __init__(
        self,
        *,
        short_term_ttl: float = 3600.0,
        long_term_max_entries: int = 10000,
        cache_max_entries: int = 5000,
        cache_ttl: float = 86400.0,
    ):
        # Short-term memory (session-scoped, with TTL)
        self._short_term: dict[str, MemoryEntry] = {}
        self._short_term_ttl = short_term_ttl

        # Long-term memory (persistent)
        self._long_term: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._long_term_max = long_term_max_entries

        # Semantic cache (content-addressable)
        self._cache: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._cache_max = cache_max_entries
        self._cache_ttl = cache_ttl

        # Knowledge graph
        self._kg_nodes: dict[str, KnowledgeNode] = {}
        self._kg_edges: list[KnowledgeEdge] = []

        # Conversation history per session
        self._conversations: dict[str, list[dict[str, str]]] = {}

    # ------------------------------------------------------------------
    # Short-term memory
    # ------------------------------------------------------------------

    def set_short_term(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store a value in short-term memory."""
        self._short_term[key] = MemoryEntry(
            key=key,
            value=value,
            created_at=time.time(),
            accessed_at=time.time(),
            ttl_seconds=ttl or self._short_term_ttl,
        )

    def get_short_term(self, key: str) -> Any:
        """Retrieve a value from short-term memory."""
        entry = self._short_term.get(key)
        if entry is None:
            return None
        if entry.is_expired:
            del self._short_term[key]
            return None
        entry.touch()
        return entry.value

    def clear_short_term(self) -> int:
        """Clear all short-term memory. Returns count of cleared entries."""
        count = len(self._short_term)
        self._short_term.clear()
        return count

    # ------------------------------------------------------------------
    # Long-term memory
    # ------------------------------------------------------------------

    def set_long_term(self, key: str, value: Any, tags: list[str] | None = None) -> None:
        """Store a value in long-term memory."""
        if key in self._long_term:
            self._long_term.move_to_end(key)
        elif len(self._long_term) >= self._long_term_max:
            self._long_term.popitem(last=False)

        self._long_term[key] = MemoryEntry(
            key=key,
            value=value,
            created_at=time.time(),
            accessed_at=time.time(),
            ttl_seconds=0,  # No expiry
            tags=tags or [],
        )

    def get_long_term(self, key: str) -> Any:
        """Retrieve a value from long-term memory."""
        entry = self._long_term.get(key)
        if entry is None:
            return None
        entry.touch()
        self._long_term.move_to_end(key)
        return entry.value

    def search_long_term(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search long-term memory by key substring or tag match."""
        query_lower = query.lower()
        results = []

        for key, entry in self._long_term.items():
            score = 0
            if query_lower in key.lower():
                score += 2
            if any(query_lower in tag.lower() for tag in entry.tags):
                score += 1
            if isinstance(entry.value, str) and query_lower in entry.value.lower():
                score += 1
            if isinstance(entry.value, dict):
                val_str = json.dumps(entry.value, default=str).lower()
                if query_lower in val_str:
                    score += 1

            if score > 0:
                results.append({
                    "key": key,
                    "value": entry.value,
                    "score": score,
                    "tags": entry.tags,
                    "access_count": entry.access_count,
                })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------
    # Semantic cache
    # ------------------------------------------------------------------

    def compute_cache_key(self, input_data: dict[str, Any], node: Any = None) -> str:
        """Compute a content-addressable cache key from input data and node config."""
        # Build a deterministic representation
        cache_parts = []

        # Include relevant input data (exclude internal keys)
        for key in sorted(input_data.keys()):
            if key.startswith("_"):
                continue
            value = input_data[key]
            if isinstance(value, (str, int, float, bool)):
                cache_parts.append(f"{key}={value}")
            elif isinstance(value, (dict, list)):
                cache_parts.append(f"{key}={json.dumps(value, sort_keys=True, default=str)[:2000]}")

        # Include model config if available
        if node and hasattr(node, "ai_config") and node.ai_config:
            cache_parts.append(f"model={node.ai_config.model}")
            cache_parts.append(f"temp={node.ai_config.temperature}")

        cache_string = "|".join(cache_parts)
        return hashlib.sha256(cache_string.encode()).hexdigest()[:32]

    def get_cached_response(self, cache_key: str) -> Any:
        """Look up a cached AI response."""
        entry = self._cache.get(cache_key)
        if entry is None:
            return None
        if entry.is_expired:
            del self._cache[cache_key]
            return None
        entry.touch()
        self._cache.move_to_end(cache_key)
        logger.debug("Cache hit: %s (accessed %d times)", cache_key[:12], entry.access_count)
        return entry.value

    def cache_response(self, cache_key: str, response: Any, ttl: float | None = None) -> None:
        """Cache an AI response."""
        if cache_key in self._cache:
            self._cache.move_to_end(cache_key)
        elif len(self._cache) >= self._cache_max:
            self._cache.popitem(last=False)

        self._cache[cache_key] = MemoryEntry(
            key=cache_key,
            value=response,
            created_at=time.time(),
            accessed_at=time.time(),
            ttl_seconds=ttl or self._cache_ttl,
        )

    def invalidate_cache(self, pattern: str | None = None) -> int:
        """Invalidate cache entries. If pattern is None, clear all."""
        if pattern is None:
            count = len(self._cache)
            self._cache.clear()
            return count

        to_remove = [k for k in self._cache if pattern in k]
        for k in to_remove:
            del self._cache[k]
        return len(to_remove)

    # ------------------------------------------------------------------
    # Semantic search (simplified in-memory; production would use vector DB)
    # ------------------------------------------------------------------

    def semantic_search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """
        Simple keyword-based semantic search across all memory tiers.
        In production, this would use a vector database (Pinecone, Weaviate, etc.).
        """
        results = []
        query_tokens = set(re.findall(r'\w+', query.lower()))

        # Search cache
        for key, entry in self._cache.items():
            if entry.is_expired:
                continue
            score = self._compute_similarity(query_tokens, entry)
            if score > 0:
                results.append({"source": "cache", "key": key, "value": entry.value, "score": score})

        # Search long-term
        for key, entry in self._long_term.items():
            score = self._compute_similarity(query_tokens, entry)
            if score > 0:
                results.append({"source": "long_term", "key": key, "value": entry.value, "score": score})

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:limit]

    def _compute_similarity(self, query_tokens: set[str], entry: MemoryEntry) -> float:
        """Compute a simple token-overlap similarity score."""
        entry_text = ""
        if isinstance(entry.value, str):
            entry_text = entry.value
        elif isinstance(entry.value, dict):
            entry_text = json.dumps(entry.value, default=str)

        entry_tokens = set(re.findall(r'\w+', entry_text.lower()))
        if not entry_tokens:
            return 0.0

        overlap = len(query_tokens & entry_tokens)
        return overlap / max(len(query_tokens), 1)

    # ------------------------------------------------------------------
    # Knowledge graph
    # ------------------------------------------------------------------

    def add_to_knowledge_graph(
        self,
        entity_id: str,
        data: Any,
        entity_type: str = "concept",
        relationships: list[dict[str, str]] | None = None,
    ) -> None:
        """Add or update a node in the knowledge graph."""
        name = entity_id
        properties = {}
        if isinstance(data, dict):
            name = data.get("name", entity_id)
            properties = data
        elif isinstance(data, str):
            name = data
            properties = {"description": data}

        self._kg_nodes[entity_id] = KnowledgeNode(
            id=entity_id,
            entity_type=entity_type,
            name=name,
            properties=properties,
            created_at=datetime.now(timezone.utc).isoformat(),
        )

        if relationships:
            for rel in relationships:
                self._kg_edges.append(KnowledgeEdge(
                    source_id=entity_id,
                    target_id=rel.get("target", ""),
                    relationship=rel.get("relationship", "related_to"),
                    weight=float(rel.get("weight", 1.0)),
                    properties=rel.get("properties", {}),
                ))

    def query_knowledge_graph(
        self,
        entity_id: str | None = None,
        entity_type: str | None = None,
        relationship: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Query the knowledge graph for nodes and relationships."""
        nodes = []
        edges = []

        for nid, node in self._kg_nodes.items():
            if entity_id and nid != entity_id:
                continue
            if entity_type and node.entity_type != entity_type:
                continue
            nodes.append({
                "id": node.id,
                "entity_type": node.entity_type,
                "name": node.name,
                "properties": node.properties,
            })

        for edge in self._kg_edges:
            if entity_id and edge.source_id != entity_id and edge.target_id != entity_id:
                continue
            if relationship and edge.relationship != relationship:
                continue
            edges.append({
                "source_id": edge.source_id,
                "target_id": edge.target_id,
                "relationship": edge.relationship,
                "weight": edge.weight,
            })

        return {"nodes": nodes[:limit], "edges": edges[:limit * 2]}

    # ------------------------------------------------------------------
    # Conversation history management
    # ------------------------------------------------------------------

    def add_conversation_message(
        self, session_id: str, role: str, content: str,
    ) -> None:
        """Add a message to conversation history."""
        if session_id not in self._conversations:
            self._conversations[session_id] = []
        self._conversations[session_id].append({
            "role": role,
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def get_conversation_history(
        self, session_id: str, max_messages: int = 20,
    ) -> list[dict[str, str]]:
        """Get recent conversation history for a session."""
        history = self._conversations.get(session_id, [])
        return history[-max_messages:]

    def compress_conversation(self, session_id: str, keep_recent: int = 5) -> str:
        """
        Compress older conversation history into a summary to save tokens.
        Keeps the most recent messages intact.
        """
        history = self._conversations.get(session_id, [])
        if len(history) <= keep_recent:
            return ""

        older = history[:-keep_recent]
        summary_parts = []
        for msg in older:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")[:200]
            summary_parts.append(f"[{role}]: {content}")

        summary = "Previous conversation summary:\n" + "\n".join(summary_parts)

        # Replace older messages with summary
        self._conversations[session_id] = [
            {"role": "system", "content": summary, "timestamp": datetime.now(timezone.utc).isoformat()},
        ] + history[-keep_recent:]

        return summary

    # ------------------------------------------------------------------
    # Context retrieval for nodes
    # ------------------------------------------------------------------

    def get_relevant_context(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Get relevant context from all memory tiers for a given query."""
        results = self.semantic_search(query, limit=limit)

        # Also check knowledge graph
        query_tokens = set(re.findall(r'\w+', query.lower()))
        for nid, node in self._kg_nodes.items():
            node_tokens = set(re.findall(r'\w+', node.name.lower()))
            overlap = len(query_tokens & node_tokens)
            if overlap > 0:
                results.append({
                    "source": "knowledge_graph",
                    "key": nid,
                    "value": node.properties,
                    "score": overlap / max(len(query_tokens), 1),
                })

        results.sort(key=lambda x: x.get("score", 0), reverse=True)
        return results[:limit]

    # ------------------------------------------------------------------
    # Statistics
    # ------------------------------------------------------------------

    def get_stats(self) -> dict[str, Any]:
        """Get memory usage statistics."""
        expired_short = sum(1 for e in self._short_term.values() if e.is_expired)
        expired_cache = sum(1 for e in self._cache.values() if e.is_expired)

        return {
            "short_term": {
                "entries": len(self._short_term),
                "expired": expired_short,
                "active": len(self._short_term) - expired_short,
            },
            "long_term": {
                "entries": len(self._long_term),
                "max_entries": self._long_term_max,
                "utilization": round(len(self._long_term) / self._long_term_max, 4),
            },
            "cache": {
                "entries": len(self._cache),
                "expired": expired_cache,
                "active": len(self._cache) - expired_cache,
                "max_entries": self._cache_max,
                "hit_rate": self._compute_cache_hit_rate(),
            },
            "knowledge_graph": {
                "nodes": len(self._kg_nodes),
                "edges": len(self._kg_edges),
            },
            "conversations": {
                "active_sessions": len(self._conversations),
                "total_messages": sum(len(msgs) for msgs in self._conversations.values()),
            },
        }

    def _compute_cache_hit_rate(self) -> float:
        """Compute cache hit rate from access counts."""
        total_accesses = sum(e.access_count for e in self._cache.values())
        if total_accesses == 0:
            return 0.0
        hits = sum(1 for e in self._cache.values() if e.access_count > 1)
        return round(hits / len(self._cache), 4) if self._cache else 0.0
