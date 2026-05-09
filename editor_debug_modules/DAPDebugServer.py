#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DAP (Debug Adapter Protocol) 调试服务器
基于 vscode-js-debug 项目的核心功能实现
用于看海量化交易系统的调试功能集成
"""

import json
import socket
import threading
import time
import logging
from typing import Dict, Any, Optional, Callable, List
from dataclasses import dataclass
from enum import Enum


class MessageType(Enum):
    """DAP消息类型"""
    REQUEST = "request"
    RESPONSE = "response"
    EVENT = "event"


@dataclass
class DAPMessage:
    """DAP协议消息结构"""
    seq: int
    type: str
    command: Optional[str] = None
    arguments: Optional[Dict[str, Any]] = None
    request_seq: Optional[int] = None
    success: Optional[bool] = None
    message: Optional[str] = None
    body: Optional[Dict[str, Any]] = None
    event: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {"seq": self.seq, "type": self.type}
        if self.command:
            result["command"] = self.command
        if self.arguments:
            result["arguments"] = self.arguments
        if self.request_seq is not None:
            result["request_seq"] = self.request_seq
        if self.success is not None:
            result["success"] = self.success
        if self.message:
            result["message"] = self.message
        if self.body:
            result["body"] = self.body
        if self.event:
            result["event"] = self.event
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DAPMessage":
        """从字典创建消息"""
        return cls(
            seq=data["seq"],
            type=data["type"],
            command=data.get("command"),
            arguments=data.get("arguments"),
            request_seq=data.get("request_seq"),
            success=data.get("success"),
            message=data.get("message"),
            body=data.get("body"),
            event=data.get("event"),
        )


class DAPTransport:
    """DAP传输层实现"""

    def __init__(self, socket_conn: socket.socket):
        self.socket = socket_conn
        self.logger = logging.getLogger(__name__)
        self._running = False
        self._message_handlers: Dict[str, Callable] = {}
        self._seq_counter = 1

    def start(self):
        """启动传输层"""
        self._running = True
        threading.Thread(target=self._receive_loop, daemon=True).start()

    def stop(self):
        """停止传输层"""
        self._running = False
        try:
            self.socket.close()
        except:  # noqa: E722
            pass

    def send_message(self, message: "DAPMessage"):
        """发送DAP消息"""
        try:
            json_data = json.dumps(message.to_dict())
            content = f"Content-Length: {len(json_data.encode('utf-8'))}\r\n\r\n{json_data}"
            self.socket.send(content.encode("utf-8"))
            self.logger.debug("Sent DAP message: %s - %s", message.type, message.command or message.event)
        except Exception as exc:
            self.logger.error("Failed to send DAP message: %s", exc)

    def register_handler(self, message_type: str, handler: Callable):
        """注册消息处理器"""
        self._message_handlers[message_type] = handler

    def _receive_loop(self):
        """接收消息循环"""
        buffer = b""
        while self._running:
            try:
                data = self.socket.recv(4096)
                if not data:
                    break

                buffer += data

                while True:
                    header_end = buffer.find(b"\r\n\r\n")
                    if header_end == -1:
                        break

                    header = buffer[:header_end].decode("utf-8")
                    content_length = None

                    for line in header.split("\r\n"):
                        if line.startswith("Content-Length:"):
                            content_length = int(line.split(":")[1].strip())
                            break

                    if content_length is None:
                        break

                    message_start = header_end + 4
                    if len(buffer) < message_start + content_length:
                        break

                    message_data = buffer[message_start : message_start + content_length]
                    buffer = buffer[message_start + content_length :]

                    try:
                        json_data = json.loads(message_data.decode("utf-8"))
                        message = DAPMessage.from_dict(json_data)
                        self._handle_message(message)
                    except json.JSONDecodeError as exc:
                        self.logger.error("Failed to parse DAP message: %s", exc)

            except Exception as exc:
                self.logger.error("Error in receive loop: %s", exc)
                break

    def _handle_message(self, message: "DAPMessage"):
        """处理接收到的消息"""
        message_key = message.command or message.event or message.type
        handler = self._message_handlers.get(message_key)

        if handler:
            try:
                handler(message)
            except Exception as exc:
                self.logger.error("Error handling message %s: %s", message_key, exc)
        else:
            self.logger.warning("No handler for message: %s", message_key)

    def get_next_seq(self) -> int:
        """获取下一个序列号"""
        seq = self._seq_counter
        self._seq_counter += 1
        return seq


class DAPDebugServer:
    """DAP调试服务器主类"""

    def __init__(self, host: str = "localhost", port: int = 4711):
        self.host = host
        self.port = port
        self.logger = logging.getLogger(__name__)
        self.server_socket: Optional[socket.socket] = None
        self.client_transports: List[DAPTransport] = []
        self._running = False

    def start(self):
        """启动调试服务器"""
        try:
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)

            self._running = True
            self.logger.info("DAP Debug Server started on %s:%s", self.host, self.port)

            threading.Thread(target=self._accept_connections, daemon=True).start()

        except Exception as exc:
            self.logger.error("Failed to start DAP server: %s", exc)
            raise

    def stop(self):
        """停止调试服务器"""
        self._running = False

        for transport in self.client_transports:
            transport.stop()
        self.client_transports.clear()

        if self.server_socket:
            try:
                self.server_socket.close()
            except:  # noqa: E722
                pass

        self.logger.info("DAP Debug Server stopped")

    def _accept_connections(self):
        """接受客户端连接"""
        while self._running:
            try:
                client_socket, addr = self.server_socket.accept()
                self.logger.info("New DAP client connected from %s", addr)

                transport = DAPTransport(client_socket)
                self._setup_transport_handlers(transport)
                transport.start()

                self.client_transports.append(transport)

            except Exception as exc:
                if self._running:
                    self.logger.error("Error accepting connection: %s", exc)

    def _setup_transport_handlers(self, transport: DAPTransport):
        """设置传输层消息处理器"""
        transport.register_handler("initialize", self._handle_initialize)
        transport.register_handler("launch", self._handle_launch)
        transport.register_handler("attach", self._handle_attach)
        transport.register_handler("setBreakpoints", self._handle_set_breakpoints)
        transport.register_handler("continue", self._handle_continue)
        transport.register_handler("next", self._handle_next)
        transport.register_handler("stepIn", self._handle_step_in)
        transport.register_handler("stepOut", self._handle_step_out)
        transport.register_handler("pause", self._handle_pause)
        transport.register_handler("stackTrace", self._handle_stack_trace)
        transport.register_handler("scopes", self._handle_scopes)
        transport.register_handler("variables", self._handle_variables)
        transport.register_handler("evaluate", self._handle_evaluate)
        transport.register_handler("disconnect", self._handle_disconnect)

    def _handle_initialize(self, message: DAPMessage):
        """处理初始化请求"""
        if not self.client_transports:
            return

        transport = self.client_transports[0]

        response = DAPMessage(
            seq=transport.get_next_seq(),
            type=MessageType.RESPONSE.value,
            request_seq=message.seq,
            success=True,
            command="initialize",
            body={
                "supportsConfigurationDoneRequest": True,
                "supportsEvaluateForHovers": True,
                "supportsStepBack": False,
                "supportsSetVariable": True,
                "supportsRestartFrame": False,
                "supportsGotoTargetsRequest": False,
                "supportsStepInTargetsRequest": False,
                "supportsCompletionsRequest": True,
                "supportsModulesRequest": False,
                "additionalModuleColumns": [],
                "supportedChecksumAlgorithms": [],
                "supportsRestartRequest": False,
                "supportsExceptionOptions": True,
                "supportsValueFormattingOptions": True,
                "supportsExceptionInfoRequest": True,
                "supportTerminateDebuggee": True,
                "supportsDelayedStackTraceLoading": True,
                "supportsLoadedSourcesRequest": False,
                "supportsLogPoints": True,
                "supportsTerminateThreadsRequest": False,
                "supportsSetExpression": False,
                "supportsTerminateRequest": True,
                "completionTriggerCharacters": [".", "["],
                "supportsBreakpointLocationsRequest": True,
            },
        )
        transport.send_message(response)

        initialized_event = DAPMessage(
            seq=transport.get_next_seq(),
            type=MessageType.EVENT.value,
            event="initialized",
        )
        transport.send_message(initialized_event)

    def _handle_launch(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_attach(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_set_breakpoints(self, message: DAPMessage):
        args = message.arguments or {}
        source = args.get("source", {})
        source_path = source.get("path", "")
        breakpoints = args.get("breakpoints", [])

        self.breakpoints[source_path] = breakpoints

        verified_breakpoints = []
        for index, breakpoint in enumerate(breakpoints, start=1):
            verified_breakpoints.append({
                "verified": True,
                "line": breakpoint.get("line", 1),
                "id": index,
            })

        response = DAPMessage(
            seq=self.client_transports[0].get_next_seq(),
            type=MessageType.RESPONSE.value,
            request_seq=message.seq,
            success=True,
            command="setBreakpoints",
            body={"breakpoints": verified_breakpoints},
        )
        self.client_transports[0].send_message(response)

    def _handle_continue(self, message: DAPMessage):
        self._send_simple_response(message, body={"allThreadsContinued": True})

    def _handle_next(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_step_in(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_step_out(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_pause(self, message: DAPMessage):
        self._send_simple_response(message)

    def _handle_stack_trace(self, message: DAPMessage):
        self._send_simple_response(message, body={"stackFrames": []})

    def _handle_scopes(self, message: DAPMessage):
        self._send_simple_response(message, body={"scopes": []})

    def _handle_variables(self, message: DAPMessage):
        self._send_simple_response(message, body={"variables": []})

    def _handle_evaluate(self, message: DAPMessage):
        self._send_simple_response(message, body={})

    def _handle_disconnect(self, message: DAPMessage):
        self._send_simple_response(message)

    def _send_simple_response(self, message: DAPMessage, body: Optional[Dict[str, Any]] = None):
        if not self.client_transports:
            return

        response = DAPMessage(
            seq=self.client_transports[0].get_next_seq(),
            type=MessageType.RESPONSE.value,
            request_seq=message.seq,
            success=True,
            command=message.command,
            body=body or {},
        )
        self.client_transports[0].send_message(response)

