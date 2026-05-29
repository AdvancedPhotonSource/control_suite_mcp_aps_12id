from __future__ import annotations

import argparse
import asyncio
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP

from .config import load_config
from .zmq_client import WorkerClient


def create_app(
    worker_endpoint: str,
    timeout_ms: int,
    host: str,
    port: int,
    path: str,
    acquire_image_defaults: dict[str, Any],
) -> FastMCP:
    mcp = FastMCP(
        "APS 12-ID Beamline Tools",
        host=host,
        port=port,
        streamable_http_path=path,
    )
    client = WorkerClient(worker_endpoint, timeout_ms)
    image_defaults = acquire_image_defaults

    async def call_worker(method: str, params: dict[str, Any]) -> Any:
        return await asyncio.to_thread(client.request, method, params)

    @mcp.tool()
    async def acquire_image(
        x_center: Annotated[
            float, "Image center X coordinate in beamline/user units."
        ] = image_defaults["x_center"],
        y_center: Annotated[
            float, "Image center Y coordinate in beamline/user units."
        ] = image_defaults["y_center"],
        size_x: Annotated[
            float, "Image scan width along X in beamline/user units."
        ] = image_defaults["size_x"],
        size_y: Annotated[
            float, "Image scan height along Y in beamline/user units."
        ] = image_defaults["size_y"],
        scan_step: Annotated[
            float, "Pixel size or scan step in beamline/user units per pixel."
        ] = image_defaults["scan_step"],
        exposure_time_s: Annotated[
            float, "Detector exposure time per image point, in seconds."
        ] = image_defaults["exposure_time_s"],
    ) -> dict[str, Any]:
        """Acquire a 2D image around (x_center, y_center).

        Coordinates are ordered as X then Y. The worker must perform any hardware
        motion synchronously and update image_0, image_km1, and image_k buffers.
        On completion, the result must include img_path for a PNG display image
        and scan_step as the pixel-size key. The current backend is a placeholder
        and does not perform hardware control yet.
        """
        return await call_worker(
            "acquire_image",
            {
                "x_center": x_center,
                "y_center": y_center,
                "size_x": size_x,
                "size_y": size_y,
                "scan_step": scan_step,
                "exposure_time_s": exposure_time_s,
            },
        )

    @mcp.tool()
    async def move_motor(
        motor_name: Annotated[str, "Beamline motor name or alias to move."],
        new_value: Annotated[float, "Requested motor target value in the motor's native engineering units."],
    ) -> dict[str, Any]:
        """Move a named motor to a new absolute value.

        The worker must execute the move synchronously and sequentially with
        other control operations. Safety limits and unit interpretation are owned
        by the worker-side control implementation. The current backend is a
        placeholder and does not perform hardware control yet.
        """
        return await call_worker(
            "move_motor",
            {
                "motor_name": motor_name,
                "new_value": new_value,
            },
        )

    @mcp.tool()
    async def dump_array(
        buffer_name: Annotated[str, "Image buffer name to save: image_0, image_km1, or image_k."],
    ) -> dict[str, str]:
        """Save an image buffer to a NumPy .npy artifact and return its path.

        This avoids embedding large arrays directly in MCP responses. The path
        must be readable by the process that consumes the returned artifact.
        """
        return await call_worker("dump_array", {"buffer_name": buffer_name})

    @mcp.tool()
    async def get_attribute_payload(
        name: Annotated[str, "Native server-side attribute name to fetch from the worker."],
    ) -> Any:
        """Return a JSON-serializable payload for a worker attribute.

        Literal values are returned as-is. NumPy arrays are encoded with dtype,
        shape, and base64 data so logic-driven clients can reconstruct them
        without this server depending on EAA.
        """
        return await call_worker("get_attribute_payload", {"name": name})

    return mcp


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the APS 12-ID MCP frontend.")
    parser.add_argument("--config", help="Path to a YAML configuration file.")
    parser.add_argument("--worker", help="ZMQ endpoint for the worker.")
    parser.add_argument("--timeout-ms", type=int, help="Worker request timeout in milliseconds.")
    parser.add_argument("--host", help="MCP HTTP bind host.")
    parser.add_argument("--port", type=int, help="MCP HTTP bind port.")
    parser.add_argument("--path", help="MCP HTTP path.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    config = load_config(args.config)
    worker_endpoint = args.worker or config["worker"]["endpoint"]
    timeout_ms = args.timeout_ms or int(config["worker"]["request_timeout_ms"])
    host = args.host or config["mcp"]["host"]
    port = args.port or int(config["mcp"]["port"])
    path = args.path or config["mcp"]["path"]

    mcp = create_app(
        worker_endpoint=worker_endpoint,
        timeout_ms=timeout_ms,
        host=host,
        port=port,
        path=path,
        acquire_image_defaults=config["tools"]["acquire_image_defaults"],
    )
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
