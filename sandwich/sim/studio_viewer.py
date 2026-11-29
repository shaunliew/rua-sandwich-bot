"""Stream the live RUA MuJoCo simulation into the Antigravity MuJoCo Studio sidecar.

Uses `mujoco.studio.launch_web` without `StepControl` so Hebbian's `serve_plants`
keeps owning physics stepping while the WebViewer renders at ~30 fps in the aux pane.
"""

from contextlib import contextmanager
import os
from pathlib import Path
import sys
import time
from typing import Iterator

from mujoco.studio import app as studio_app
from mujoco.studio import launch_web
from mujoco.studio import messages
from mujoco.studio import plugin
from mujoco.studio import sim_history
from mujoco.studio import viewer_protocol

STUDIOD_SCRIPTS = (
    Path.home()
    / ".gemini"
    / "config"
    / "plugins"
    / "robotics"
    / "skills"
    / "mujoco-studio-sidecar"
    / "scripts"
)


def _import_studiod():
    """Import the robotics plugin's studiod helpers so the aux pane auto-connects."""
    import types

    pkg_dir = STUDIOD_SCRIPTS / "studiod"
    if "studiod" not in sys.modules and pkg_dir.is_dir():
        pkg = types.ModuleType("studiod")
        pkg.__path__ = [str(pkg_dir)]
        pkg.__package__ = "studiod"
        sys.modules["studiod"] = pkg
    from studiod import control, discovery, plugins, state

    return control, discovery, plugins, state


def _make_context_plugin(daemon_state, request_event_cls):
    """Build a SimPlugin typed to the exact RequestContextSnapshotEvent class."""

    class _ContextSimPlugin(plugin.SimPlugin):
        @messages.handler
        def on_request_context_snapshot(self, event: request_event_cls) -> None:
            if self.handle.model is not None and self.handle.data is not None:
                daemon_state.capture_context_snapshot(
                    self.handle.model, self.handle.data, event=event
                )

    return _ContextSimPlugin()


class StudioSession:
    """Thin wrapper around a live `ViewerHandle` for external-stepping loops."""

    def __init__(self, handle, daemon_state) -> None:
        self.handle = handle
        self._daemon_state = daemon_state

    def is_running(self) -> bool:
        return bool(self.handle.is_running())

    def sync(self, model, data) -> None:
        if not self.handle.is_running():
            return
        self.handle.sync(model, data)
        self._daemon_state.record_trajectory_sample(model, data)


@contextmanager
def open_studio(
    model,
    data,
    workspace_dir: Path,
    *,
    scene_name: str = "sandwich_environment.xml",
    compact_ui: bool = True,
) -> Iterator[StudioSession]:
    """Start MuJoCo Studio WebViewer and register it with the Antigravity sidecar."""
    control, discovery, daemon_plugins, state = _import_studiod()
    workspace_dir = workspace_dir.resolve()
    session_paths = discovery.default_session_paths()
    discovery.shutdown_previous_daemon_if_running(session_paths)

    handle_ref: list = [None]
    sim_plugin_ref: list = [None]
    control_port_holder: list[int] = [0]

    def notify(event_type: str, extra: dict | None = None) -> None:
        url = discovery.discover_sidecar_notify_url()
        if not url:
            return
        payload = {
            "event": event_type,
            "pid": os.getpid(),
            "http_port": daemon_state.wait_for_viewer_http_port(timeout=0.05),
            "control_port": control_port_holder[0],
            "workspace_dir": str(daemon_state.workspace_dir),
            "runtime_dir": str(daemon_state.runtime_dir),
            "status_file": str(daemon_state.status_file),
            "snapshot_file": str(daemon_state.snapshot_file),
            "scene_source": scene_name,
        }
        if extra:
            payload.update(extra)
        discovery.post_json(url, payload, timeout=0.5)

    runtime_dir = state.default_runtime_dir(workspace_dir)
    daemon_state = state.DaemonState(
        workspace_dir=workspace_dir,
        scene_file=scene_name,
        runtime_dir=runtime_dir,
        on_context_captured=lambda snap: notify(
            "context_captured", {"timestamp": snap.get("timestamp")}
        ),
        on_status_changed=lambda status: notify("status_changed", {"ok": status.get("ok", True)}),
    )
    server, control_port = control.start_control_server(daemon_state, handle_ref, sim_plugin_ref)
    control_port_holder[0] = control_port

    viewer_plugin = daemon_plugins.DaemonViewerPlugin(daemon_state, compact_ui=compact_ui)
    context_plugin = _make_context_plugin(daemon_state, state.RequestContextSnapshotEvent)
    config = viewer_protocol.ViewerConfig(
        title="Sandwich Bot — MuJoCo Studio",
        gfx="web",
        http_port=0,
        open_browser=False,
    )
    app_config = studio_app.Config(
        show_options=not compact_ui,
        show_inspector=not compact_ui,
    )
    session_published = False
    try:
        with launch_web.launch(
            config,
            plugins=[
                studio_app.App(app_config),
                viewer_plugin,
                context_plugin,
                sim_history.SimHistory(),
            ],
        ) as handle:
            handle_ref[0] = handle
            handle.set_model(model, data=data)
            # Pump sync briefly until the viewer thread reports its bound HTTP port.
            deadline = time.monotonic() + 10.0
            viewer_http_port = 0
            while handle.is_running() and time.monotonic() < deadline:
                handle.sync(model, data)
                viewer_http_port = daemon_state.wait_for_viewer_http_port(timeout=0.05)
                if viewer_http_port > 0:
                    break
            if viewer_http_port <= 0:
                raise RuntimeError("MuJoCo Studio WebViewer failed to bind an HTTP port")
            daemon_state.record_status("scene", ok=True, error=None, source=scene_name)
            payload = {
                "pid": os.getpid(),
                "http_port": viewer_http_port,
                "control_port": control_port,
                "workspace_dir": str(daemon_state.workspace_dir),
                "runtime_dir": str(daemon_state.runtime_dir),
                "status_file": str(daemon_state.status_file),
                "snapshot_file": str(daemon_state.snapshot_file),
                "scene_source": scene_name,
                "started_at": time.time(),
                "auto_open_pane": True,
            }
            discovery.write_session_files(session_paths, payload)
            session_published = True
            notify("session_started", payload)
            print(
                f"[studio] Ready: WebViewer=http://127.0.0.1:{viewer_http_port} "
                f"Control=http://127.0.0.1:{control_port}",
                flush=True,
            )
            yield StudioSession(handle, daemon_state)
    finally:
        if session_published:
            discovery.remove_session_files(session_paths, pid=os.getpid())
            notify("session_stopped", {"http_port": 0, "control_port": 0})
        server.shutdown()
        server.server_close()
