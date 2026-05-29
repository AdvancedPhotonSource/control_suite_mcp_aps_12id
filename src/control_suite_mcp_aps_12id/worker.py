from __future__ import annotations

import argparse
import base64
from pathlib import Path
from typing import Any

import numpy as np
import zmq

from .config import ensure_artifact_dir, load_config
from .protocol import Command, error_response, ok_response


class InstrumentWorker:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.artifact_dir = ensure_artifact_dir(config)
        self.image_0: np.ndarray | None = None
        self.image_km1: np.ndarray | None = None
        self.image_k: np.ndarray | None = None

    def dispatch(self, command: Command) -> Any:
        handlers = {
            "health": self.health,
            "acquire_image": self.acquire_image,
            "move_motor": self.move_motor,
            "dump_array": self.dump_array,
            "get_attribute_payload": self.get_attribute_payload,
        }
        handler = handlers.get(command.method)
        if handler is None:
            raise ValueError(f"Unknown worker method: {command.method}")
        return handler(**command.params)

    def health(self) -> dict[str, str]:
        return {"status": "ok"}

    def acquire_image(
        self,
        x_center: float,
        y_center: float,
        size_x: float,
        size_y: float,
        scan_step: float,
        exposure_time_s: float,
    ) -> dict[str, Any]:
        """Placeholder for synchronous APS 12-ID image acquisition."""
        raise NotImplementedError("APS 12-ID image acquisition backend is not implemented yet.")

    def move_motor(self, motor_name: str, new_value: float) -> dict[str, Any]:
        """Placeholder for synchronous APS 12-ID motor movement."""
        raise NotImplementedError("APS 12-ID motor control backend is not implemented yet.")

    def dump_array(self, buffer_name: str) -> dict[str, str]:
        if buffer_name not in {"image_0", "image_km1", "image_k"}:
            raise ValueError("buffer_name must be one of: image_0, image_km1, image_k")

        array = getattr(self, buffer_name)
        if array is None:
            raise ValueError(f"Image buffer is empty: {buffer_name}")

        path = self.artifact_dir / f"{buffer_name}.npy"
        np.save(path, array)
        return {"array_path": str(path)}

    def get_attribute_payload(self, name: str) -> Any:
        if not hasattr(self, name):
            raise AttributeError(f"Unknown worker attribute: {name}")
        return encode_attribute_payload(getattr(self, name))


def encode_attribute_payload(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        contiguous = np.ascontiguousarray(value)
        return {
            "encoding": "base64",
            "dtype": str(contiguous.dtype),
            "shape": list(contiguous.shape),
            "data": base64.b64encode(contiguous.tobytes()).decode("ascii"),
        }
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [encode_attribute_payload(item) for item in value]
    if isinstance(value, tuple):
        return [encode_attribute_payload(item) for item in value]
    if isinstance(value, dict):
        return {str(key): encode_attribute_payload(item) for key, item in value.items()}
    raise TypeError(f"Attribute is not JSON serializable: {type(value).__name__}")


def serve(bind: str, config: dict[str, Any]) -> None:
    worker = InstrumentWorker(config)
    context = zmq.Context.instance()
    socket = context.socket(zmq.REP)
    socket.bind(bind)
    try:
        while True:
            try:
                command = Command.from_json(socket.recv_json())
                socket.send_json(ok_response(worker.dispatch(command)))
            except KeyboardInterrupt:
                raise
            except Exception as exc:
                socket.send_json(error_response(str(exc)))
    finally:
        socket.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the APS 12-ID instrument worker.")
    parser.add_argument("--config", help="Path to a YAML configuration file.")
    parser.add_argument("--bind", help="ZMQ endpoint to bind.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    config = load_config(args.config)
    bind = args.bind or config["worker"]["endpoint"]
    try:
        serve(bind, config)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
