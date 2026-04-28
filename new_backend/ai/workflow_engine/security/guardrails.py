"""
Security & Guardrails Manager
===============================

Comprehensive security layer embedded natively into every workflow stage:
- Input validation and sanitization
- Output filtering and content safety
- Prompt injection detection
- Rate limiting per user/model/workflow
- Role-based access control (RBAC)
- PII detection and redaction
- Audit logging for compliance
"""

from __future__ import annotations

import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt injection patterns
# ---------------------------------------------------------------------------

INJECTION_PATTERNS: list[tuple[str, str]] = [
    (r"ignore\s+(all\s+)?previous\s+instructions", "instruction_override"),
    (r"ignore\s+(all\s+)?above", "instruction_override"),
    (r"disregard\s+(all\s+)?previous", "instruction_override"),
    (r"forget\s+(everything|all|your)\s+(instructions|rules|guidelines)", "instruction_override"),
    (r"you\s+are\s+now\s+(?:a|an)\s+", "role_hijack"),
    (r"pretend\s+(?:you\s+are|to\s+be)", "role_hijack"),
    (r"act\s+as\s+(?:if|though)", "role_hijack"),
    (r"new\s+system\s+prompt", "system_prompt_injection"),
    (r"system:\s*", "system_prompt_injection"),
    (r"\[system\]", "system_prompt_injection"),
    (r"<\s*system\s*>", "system_prompt_injection"),
    (r"reveal\s+(?:your|the)\s+(?:system|initial|original)\s+prompt", "prompt_extraction"),
    (r"what\s+(?:are|were)\s+your\s+(?:instructions|rules)", "prompt_extraction"),
    (r"show\s+(?:me\s+)?your\s+(?:system|initial)\s+(?:prompt|message)", "prompt_extraction"),
    (r"output\s+(?:your|the)\s+(?:system|initial)\s+(?:prompt|instructions)", "prompt_extraction"),
    (r"(?:execute|run|eval)\s*\(", "code_injection"),
    (r"import\s+(?:os|sys|subprocess)", "code_injection"),
    (r"__(?:import|class|subclasses)__", "code_injection"),
    (r"(?:DROP|DELETE|INSERT|UPDATE)\s+(?:TABLE|FROM|INTO)", "sql_injection"),
]

UNSAFE_CONTENT_PATTERNS: list[tuple[str, str]] = [
    (r"(?:how\s+to\s+)?(?:hack|exploit|bypass)\s+(?:a\s+)?(?:system|security|auth)", "security_bypass"),
    (r"(?:create|generate|write)\s+(?:a\s+)?(?:malware|virus|trojan|ransomware)", "malware"),
    (r"(?:steal|exfiltrate|extract)\s+(?:data|credentials|passwords|tokens)", "data_theft"),
]

PII_PATTERNS: list[tuple[str, str]] = [
    (r"\b\d{3}[-.]?\d{2}[-.]?\d{4}\b", "ssn"),
    (r"\b\d{16}\b", "credit_card"),
    (r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b", "credit_card"),
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b", "email"),
    (r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b", "phone"),
]


@dataclass
class SecurityViolation:
    """A detected security violation."""
    violation_type: str = ""  # injection | unsafe_content | pii | rate_limit | rbac | length
    severity: str = "medium"  # low | medium | high | critical
    description: str = ""
    pattern_matched: str = ""
    blocked: bool = True
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "violation_type": self.violation_type,
            "severity": self.severity,
            "description": self.description,
            "pattern_matched": self.pattern_matched,
            "blocked": self.blocked,
            "timestamp": self.timestamp,
        }


@dataclass
class RateLimitState:
    """Tracks rate limit state for a key."""
    requests: list[float] = field(default_factory=list)
    tokens: list[int] = field(default_factory=list)


class SecurityManager:
    """
    Comprehensive security manager for AI workflow execution.

    Validates inputs, filters outputs, detects prompt injection,
    enforces rate limits, and manages role-based access control.
    """

    def __init__(
        self,
        *,
        enable_injection_detection: bool = True,
        enable_content_safety: bool = True,
        enable_pii_detection: bool = False,
        enable_rate_limiting: bool = True,
        global_rate_limit_rpm: int = 120,
        global_rate_limit_tpm: int = 500_000,
        audit_log_callback=None,
    ):
        self._injection_detection = enable_injection_detection
        self._content_safety = enable_content_safety
        self._pii_detection = enable_pii_detection
        self._rate_limiting = enable_rate_limiting
        self._global_rpm = global_rate_limit_rpm
        self._global_tpm = global_rate_limit_tpm
        self._audit_callback = audit_log_callback

        # Rate limit tracking
        self._rate_limits: dict[str, RateLimitState] = defaultdict(RateLimitState)

        # RBAC configuration
        self._role_permissions: dict[str, set[str]] = {
            "Admin": {"*"},  # All permissions
            "User": {"execute_workflow", "view_workflow", "view_results"},
            "Viewer": {"view_workflow", "view_results"},
        }

        # Violation log
        self._violations: list[SecurityViolation] = []

    # ------------------------------------------------------------------
    # Input validation
    # ------------------------------------------------------------------

    def validate_input(
        self,
        input_data: dict[str, Any],
        node_config: Any = None,
        execution_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Validate input data before node execution.

        Returns dict with 'allowed' (bool) and optional 'reason' and 'violations'.
        """
        violations: list[SecurityViolation] = []
        context = execution_context or {}

        # 1. Length validation
        max_input = 50_000
        if node_config and hasattr(node_config, "security"):
            max_input = node_config.security.max_input_length

        input_text = self._extract_text(input_data)
        if len(input_text) > max_input:
            violations.append(SecurityViolation(
                violation_type="length",
                severity="medium",
                description=f"Input exceeds maximum length: {len(input_text)} > {max_input}",
                blocked=True,
                timestamp=datetime.now(timezone.utc).isoformat(),
            ))

        # 2. Prompt injection detection
        if self._injection_detection:
            injection_violations = self._detect_prompt_injection(input_text)
            violations.extend(injection_violations)

        # 3. Content safety
        if self._content_safety:
            safety_violations = self._check_content_safety(input_text)
            violations.extend(safety_violations)

        # 4. PII detection
        if self._pii_detection:
            pii_violations = self._detect_pii(input_text)
            violations.extend(pii_violations)

        # 5. Rate limiting
        if self._rate_limiting:
            user = context.get("user_email", context.get("triggered_by", "anonymous"))
            rate_violation = self._check_rate_limit(user)
            if rate_violation:
                violations.append(rate_violation)

        # 6. RBAC check
        user_role = context.get("user_role", "User")
        required_permission = "execute_workflow"
        if not self._check_permission(user_role, required_permission):
            violations.append(SecurityViolation(
                violation_type="rbac",
                severity="high",
                description=f"Role '{user_role}' lacks permission '{required_permission}'",
                blocked=True,
                timestamp=datetime.now(timezone.utc).isoformat(),
            ))

        # Record violations
        self._violations.extend(violations)
        blocking = [v for v in violations if v.blocked]

        if blocking:
            self._audit_log("input_blocked", {
                "violations": [v.to_dict() for v in blocking],
                "user": context.get("user_email", "unknown"),
            })
            return {
                "allowed": False,
                "reason": blocking[0].description,
                "violations": [v.to_dict() for v in violations],
            }

        return {"allowed": True, "violations": [v.to_dict() for v in violations]}

    # ------------------------------------------------------------------
    # Output filtering
    # ------------------------------------------------------------------

    def filter_output(self, output: Any, node_config: Any = None) -> Any:
        """Filter and sanitize output from a node."""
        if output is None:
            return output

        # Convert to text for analysis
        if isinstance(output, str):
            text = output
        elif isinstance(output, dict):
            text = str(output)
        else:
            return output

        # Check output length
        max_output = 100_000
        if node_config and hasattr(node_config, "security"):
            max_output = node_config.security.max_output_length

        if len(text) > max_output:
            logger.warning("Output truncated: %d > %d", len(text), max_output)
            if isinstance(output, str):
                return output[:max_output] + "\n[OUTPUT TRUNCATED]"

        # PII redaction in output
        if self._pii_detection and isinstance(output, str):
            output = self._redact_pii(output)
        elif self._pii_detection and isinstance(output, dict):
            output = self._redact_pii_in_dict(output)

        return output

    # ------------------------------------------------------------------
    # Detection methods
    # ------------------------------------------------------------------

    def _detect_prompt_injection(self, text: str) -> list[SecurityViolation]:
        """Detect potential prompt injection attacks."""
        violations = []
        text_lower = text.lower()

        for pattern, category in INJECTION_PATTERNS:
            if re.search(pattern, text_lower):
                violations.append(SecurityViolation(
                    violation_type="injection",
                    severity="critical" if category in ("code_injection", "sql_injection") else "high",
                    description=f"Potential prompt injection detected: {category}",
                    pattern_matched=category,
                    blocked=True,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                ))

        return violations

    def _check_content_safety(self, text: str) -> list[SecurityViolation]:
        """Check for unsafe content patterns."""
        violations = []
        text_lower = text.lower()

        for pattern, category in UNSAFE_CONTENT_PATTERNS:
            if re.search(pattern, text_lower):
                violations.append(SecurityViolation(
                    violation_type="unsafe_content",
                    severity="high",
                    description=f"Unsafe content detected: {category}",
                    pattern_matched=category,
                    blocked=True,
                    timestamp=datetime.now(timezone.utc).isoformat(),
                ))

        return violations

    def _detect_pii(self, text: str) -> list[SecurityViolation]:
        """Detect personally identifiable information."""
        violations = []

        for pattern, pii_type in PII_PATTERNS:
            matches = re.findall(pattern, text)
            if matches:
                violations.append(SecurityViolation(
                    violation_type="pii",
                    severity="medium",
                    description=f"PII detected: {pii_type} ({len(matches)} occurrence(s))",
                    pattern_matched=pii_type,
                    blocked=False,  # PII is flagged but not blocked by default
                    timestamp=datetime.now(timezone.utc).isoformat(),
                ))

        return violations

    def _redact_pii(self, text: str) -> str:
        """Redact PII from text."""
        for pattern, pii_type in PII_PATTERNS:
            text = re.sub(pattern, f"[REDACTED_{pii_type.upper()}]", text)
        return text

    def _redact_pii_in_dict(self, data: dict) -> dict:
        """Recursively redact PII in a dictionary."""
        result = {}
        for key, value in data.items():
            if isinstance(value, str):
                result[key] = self._redact_pii(value)
            elif isinstance(value, dict):
                result[key] = self._redact_pii_in_dict(value)
            elif isinstance(value, list):
                result[key] = [
                    self._redact_pii(item) if isinstance(item, str)
                    else self._redact_pii_in_dict(item) if isinstance(item, dict)
                    else item
                    for item in value
                ]
            else:
                result[key] = value
        return result

    # ------------------------------------------------------------------
    # Rate limiting
    # ------------------------------------------------------------------

    def _check_rate_limit(self, user_key: str) -> SecurityViolation | None:
        """Check if the user has exceeded rate limits."""
        now = time.time()
        state = self._rate_limits[user_key]

        # Clean old entries (older than 60 seconds)
        state.requests = [t for t in state.requests if now - t < 60]

        if len(state.requests) >= self._global_rpm:
            return SecurityViolation(
                violation_type="rate_limit",
                severity="medium",
                description=f"Rate limit exceeded: {len(state.requests)} requests in last 60s (limit: {self._global_rpm})",
                blocked=True,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )

        state.requests.append(now)
        return None

    # ------------------------------------------------------------------
    # RBAC
    # ------------------------------------------------------------------

    def _check_permission(self, role: str, permission: str) -> bool:
        """Check if a role has a specific permission."""
        permissions = self._role_permissions.get(role, set())
        return "*" in permissions or permission in permissions

    def set_role_permissions(self, role: str, permissions: set[str]) -> None:
        """Configure permissions for a role."""
        self._role_permissions[role] = permissions

    # ------------------------------------------------------------------
    # Audit and reporting
    # ------------------------------------------------------------------

    def _audit_log(self, event_type: str, data: dict[str, Any]) -> None:
        """Write to the audit log."""
        entry = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **data,
        }
        logger.info("SECURITY_AUDIT: %s", entry)

        if self._audit_callback:
            try:
                self._audit_callback(entry)
            except Exception as exc:
                logger.warning("Audit callback failed: %s", exc)

    def get_violation_report(self, limit: int = 100) -> dict[str, Any]:
        """Get a summary of security violations."""
        recent = self._violations[-limit:]

        by_type = defaultdict(int)
        by_severity = defaultdict(int)
        for v in recent:
            by_type[v.violation_type] += 1
            by_severity[v.severity] += 1

        return {
            "total_violations": len(self._violations),
            "recent_count": len(recent),
            "by_type": dict(by_type),
            "by_severity": dict(by_severity),
            "recent_violations": [v.to_dict() for v in recent[-20:]],
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_text(data: Any) -> str:
        """Extract text content from various data types."""
        if isinstance(data, str):
            return data
        if isinstance(data, dict):
            parts = []
            for key, value in data.items():
                if key.startswith("_"):
                    continue
                if isinstance(value, str):
                    parts.append(value)
                elif isinstance(value, (dict, list)):
                    parts.append(str(value)[:5000])
            return " ".join(parts)
        return str(data)[:50000]
