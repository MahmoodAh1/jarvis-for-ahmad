# Writing a plugin

A plugin is a folder with two files. Anything it registers — tools especially — is
picked up automatically and exposed to the LLM, the agents, and the desktop UI.

## Layout

```
plugins/my_plugin/
├── plugin.yaml     # manifest
└── plugin.py       # a Plugin(BasePlugin) class
```

## Manifest (`plugin.yaml`)

```yaml
name: my_plugin              # lowercase, [a-z0-9_-]
version: 1.0.0               # semver
description: What it does
author: you
requires_core: ">=0.1"       # core version constraint
permissions: [network]       # capability scopes it needs (must be granted)
settings_schema: {}          # optional; rendered in Settings
```

## Implementation (`plugin.py`)

```python
from assistant.plugins.sdk import BasePlugin, PermissionTier, PluginContext, ToolSpec

class Plugin(BasePlugin):
    async def setup(self, ctx: PluginContext) -> None:
        # Optional: require a declared scope before doing anything privileged.
        # ctx.require("network")

        async def greet(name: str) -> str:
            return f"Hello, {name}!"

        ctx.register_tool(
            ToolSpec(
                name="my_plugin.greet",          # must be namespaced with the plugin name
                description="Greet someone by name.",
                parameters_schema={
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
                tier=PermissionTier.SAFE,
            ),
            greet,
        )

    async def start(self) -> None: ...   # optional background work
    async def stop(self) -> None: ...    # optional cleanup
```

Import **only** from `assistant.plugins.sdk` — it is the frozen public API. The rest of
`assistant.*` is internal and may change.

## The PluginContext

The context is the only capability surface a plugin gets:

- `ctx.register_tool(spec, handler)` — tools must be named `<plugin>.<tool>`
- `ctx.subscribe(pattern, handler)` / `ctx.publish(event)` — scoped bus access
- `ctx.config` — this plugin's validated settings section
- `ctx.logger` — a namespaced logger
- `ctx.granted(scope)` / `ctx.require(scope)` — permission checks

## Distribution

- **Bundled / local** — drop the folder in `plugins/`; it loads on next start.
- **Installable** — publish a package that registers a `jarvis.plugins` entry point
  pointing at your `Plugin` class; `uv pip install jarvis-plugin-x` makes it available.

## Isolation guarantees

A plugin with a bad manifest, a version mismatch, an ungranted permission, or a crash in
`setup()` is marked FAILED and skipped — startup continues and every other plugin still
loads. Its tools and subscriptions are torn down cleanly on stop.

See the bundled `plugins/calculator`, `plugins/unit_convert`, and `plugins/system_info`
for complete, tested examples.
