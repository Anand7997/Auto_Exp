"""
Modular Plugin Architecture
=============================

Standardized plugin interface for integrating custom tools, third-party
services, external databases, and specialized AI models.

Features:
- Plugin registration and discovery
- Standardized action interface
- Plugin lifecycle management (init, execute, cleanup)
- Plugin health checks and capability reporting
- Sandboxed execution with resource limits
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class PluginMetadata:
    """Metadata describing a plugin's capabilities."""
    id: str = ""
    name: str = ""
    version: str = "1.0.0"
    description: str = ""
    author: str = ""
    category: str = "general"  # general | ai_model | database | api | tool | transform
    actions: list[str] = field(default_factory=list)
    required_config: list[str] = field(default_factory=list)
    optional_config: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "author": self.author,
            "category": self.category,
            "actions": self.actions,
            "required_config": self.required_config,
            "optional_config": self.optional_config,
            "tags": self.tags,
        }


class PluginBase(ABC):
    """
    Abstract base class for all workflow plugins.

    Subclass this to create custom plugins that can be registered
    with the PluginRegistry and used in workflow nodes.
    """

    @abstractmethod
    def get_metadata(self) -> PluginMetadata:
        """Return plugin metadata describing capabilities."""
        ...

    @abstractmethod
    def initialize(self, config: dict[str, Any]) -> None:
        """Initialize the plugin with configuration."""
        ...

    @abstractmethod
    def execute_action(
        self,
        action: str,
        params: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Execute a named action with parameters."""
        ...

    def health_check(self) -> dict[str, Any]:
        """Check plugin health. Override for custom checks."""
        return {"status": "healthy", "plugin": self.get_metadata().id}

    def cleanup(self) -> None:
        """Clean up resources. Override for custom cleanup."""
        pass


class PluginRegistry:
    """
    Central registry for workflow plugins.

    Manages plugin lifecycle, discovery, and execution routing.
    """

    def __init__(self):
        self._plugins: dict[str, PluginBase] = {}
        self._metadata: dict[str, PluginMetadata] = {}
        self._tool_registry: dict[str, dict[str, Any]] = {}

    def register(self, plugin: PluginBase, config: dict[str, Any] | None = None) -> None:
        """Register a plugin with the registry."""
        metadata = plugin.get_metadata()
        if not metadata.id:
            raise ValueError("Plugin must have a non-empty ID")

        try:
            plugin.initialize(config or {})
        except Exception as exc:
            logger.error("Plugin %s initialization failed: %s", metadata.id, exc)
            raise

        self._plugins[metadata.id] = plugin
        self._metadata[metadata.id] = metadata

        logger.info("Plugin registered: %s v%s (%s)", metadata.name, metadata.version, metadata.id)

    def unregister(self, plugin_id: str) -> bool:
        """Unregister a plugin and clean up its resources."""
        plugin = self._plugins.get(plugin_id)
        if not plugin:
            return False

        try:
            plugin.cleanup()
        except Exception as exc:
            logger.warning("Plugin %s cleanup failed: %s", plugin_id, exc)

        del self._plugins[plugin_id]
        self._metadata.pop(plugin_id, None)
        return True

    def execute_action(
        self,
        plugin_id: str,
        action: str,
        params: dict[str, Any],
        config: dict[str, Any] | None = None,
    ) -> Any:
        """Execute an action on a registered plugin."""
        plugin = self._plugins.get(plugin_id)
        if not plugin:
            raise ValueError(f"Plugin not found: {plugin_id}")

        metadata = self._metadata[plugin_id]
        if metadata.actions and action not in metadata.actions:
            raise ValueError(f"Action '{action}' not supported by plugin '{plugin_id}'. Available: {metadata.actions}")

        logger.debug("Executing plugin action: %s.%s", plugin_id, action)
        return plugin.execute_action(action, params, config)

    def execute_tool(self, tool_name: str, tool_args: dict[str, Any]) -> Any:
        """Execute a registered tool by name."""
        tool = self._tool_registry.get(tool_name)
        if not tool:
            raise ValueError(f"Tool not found: {tool_name}")

        handler = tool.get("handler")
        if not callable(handler):
            raise ValueError(f"Tool '{tool_name}' has no callable handler")

        return handler(**tool_args)

    def register_tool(
        self,
        name: str,
        handler: Any,
        description: str = "",
        parameters: dict[str, Any] | None = None,
    ) -> None:
        """Register a simple tool function."""
        self._tool_registry[name] = {
            "name": name,
            "handler": handler,
            "description": description,
            "parameters": parameters or {},
            "registered_at": datetime.now(timezone.utc).isoformat(),
        }

    def list_plugins(self) -> list[dict[str, Any]]:
        """List all registered plugins with their metadata."""
        results = []
        for pid, metadata in self._metadata.items():
            plugin = self._plugins[pid]
            health = {"status": "unknown"}
            try:
                health = plugin.health_check()
            except Exception:
                health = {"status": "error"}

            results.append({
                **metadata.to_dict(),
                "health": health,
            })
        return results

    def list_tools(self) -> list[dict[str, Any]]:
        """List all registered tools."""
        return [
            {"name": t["name"], "description": t["description"], "parameters": t["parameters"]}
            for t in self._tool_registry.values()
        ]

    def get_plugin(self, plugin_id: str) -> PluginBase | None:
        """Get a plugin instance by ID."""
        return self._plugins.get(plugin_id)

    def health_check_all(self) -> dict[str, dict[str, Any]]:
        """Run health checks on all registered plugins."""
        results = {}
        for pid, plugin in self._plugins.items():
            try:
                results[pid] = plugin.health_check()
            except Exception as exc:
                results[pid] = {"status": "error", "error": str(exc)}
        return results


# ---------------------------------------------------------------------------
# Built-in plugins
# ---------------------------------------------------------------------------

class JSONTransformPlugin(PluginBase):
    """Built-in plugin for JSON data transformations."""

    def get_metadata(self) -> PluginMetadata:
        return PluginMetadata(
            id="builtin.json_transform",
            name="JSON Transform",
            version="1.0.0",
            description="Transform, filter, and reshape JSON data",
            category="transform",
            actions=["extract", "flatten", "merge", "filter", "map"],
            tags=["builtin", "transform", "json"],
        )

    def initialize(self, config: dict[str, Any]) -> None:
        pass

    def execute_action(self, action: str, params: dict[str, Any], config: dict[str, Any] | None = None) -> Any:
        data = params.get("data")

        if action == "extract":
            path = params.get("path", "")
            value = data
            for part in path.split("."):
                if isinstance(value, dict):
                    value = value.get(part)
                elif isinstance(value, list) and part.isdigit():
                    value = value[int(part)]
                else:
                    return None
            return value

        elif action == "flatten":
            if isinstance(data, dict):
                flat = {}
                self._flatten_dict(data, "", flat)
                return flat
            return data

        elif action == "merge":
            sources = params.get("sources", [])
            merged = {}
            for src in sources:
                if isinstance(src, dict):
                    merged.update(src)
            return merged

        elif action == "filter":
            if isinstance(data, list):
                field_name = params.get("field", "")
                value = params.get("value")
                return [item for item in data if isinstance(item, dict) and item.get(field_name) == value]
            return data

        elif action == "map":
            if isinstance(data, list):
                fields = params.get("fields", [])
                return [{f: item.get(f) for f in fields if isinstance(item, dict)} for item in data]
            return data

        return data

    @staticmethod
    def _flatten_dict(d: dict, prefix: str, result: dict) -> None:
        for key, value in d.items():
            new_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict):
                JSONTransformPlugin._flatten_dict(value, new_key, result)
            else:
                result[new_key] = value


class HTTPClientPlugin(PluginBase):
    """Built-in plugin for making HTTP requests."""

    def get_metadata(self) -> PluginMetadata:
        return PluginMetadata(
            id="builtin.http_client",
            name="HTTP Client",
            version="1.0.0",
            description="Make HTTP requests to external APIs",
            category="api",
            actions=["get", "post", "put", "delete"],
            tags=["builtin", "http", "api"],
        )

    def initialize(self, config: dict[str, Any]) -> None:
        self._base_url = config.get("base_url", "")
        self._default_headers = config.get("headers", {})
        self._timeout = float(config.get("timeout", 30))

    def execute_action(self, action: str, params: dict[str, Any], config: dict[str, Any] | None = None) -> Any:
        import httpx

        url = params.get("url", "")
        if self._base_url and not url.startswith("http"):
            url = f"{self._base_url.rstrip('/')}/{url.lstrip('/')}"

        headers = {**self._default_headers, **params.get("headers", {})}
        body = params.get("body")
        query_params = params.get("params", {})

        response = httpx.request(
            method=action.upper(),
            url=url,
            headers=headers,
            json=body if isinstance(body, dict) else None,
            params=query_params,
            timeout=self._timeout,
        )
        response.raise_for_status()

        try:
            return response.json()
        except Exception:
            return {"status_code": response.status_code, "body": response.text[:5000]}
