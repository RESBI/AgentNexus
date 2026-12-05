from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


# ---------- Agent Key Models ----------

class AgentKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    allowed_extensions: list[Literal["mcp", "sandbox", "compute"]] = Field(
        default_factory=lambda: ["mcp", "sandbox", "compute"]
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class AgentKeyResponse(BaseModel):
    id: str
    name: str
    description: str
    key_prefix: str
    status: Literal["active", "revoked"]
    online: bool = False
    allowed_extensions: list[str] = Field(default_factory=list)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    last_seen_at: Optional[str] = None


class AgentKeyCreatedResponse(AgentKeyResponse):
    plaintext_key: str


# ---------- File Models ----------

class FileMeta(BaseModel):
    id: str
    original_name: str
    mime_type: str
    size_bytes: int
    sha256: str
    is_image: bool
    uploaded_by: str
    download_url: str
    created_at: str


# ---------- Session & Message Models ----------

class SessionCreate(BaseModel):
    title: str = Field(default="新会话", min_length=1, max_length=200)
    agent_key_id: Optional[str] = None
    config: dict[str, Any] = Field(default_factory=dict)


class SessionUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    agent_key_id: Optional[str] = None
    config: Optional[dict[str, Any]] = None


class SessionResponse(BaseModel):
    id: str
    title: str
    agent_key_id: Optional[str] = None
    config: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


class MessageResponse(BaseModel):
    id: str
    session_id: str
    role: Literal["user", "assistant", "system"]
    content: str
    task_id: Optional[str] = None
    attachments: list[FileMeta] = Field(default_factory=list)
    created_at: str


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1)
    agent_key_id: Optional[str] = None
    attachment_ids: list[str] = Field(default_factory=list)
    extensions: dict[str, Any] = Field(default_factory=dict)
    timeout_sec: Optional[int] = Field(default=None, ge=5, le=3600)


# ---------- Task Models ----------

class TaskResponse(BaseModel):
    id: str
    session_id: str
    agent_key_id: str
    user_message_id: Optional[str] = None
    assistant_message_id: Optional[str] = None
    prompt: str
    status: Literal["queued", "assigned", "running", "completed", "failed", "cancelled"]
    input_files: list[FileMeta] = Field(default_factory=list)
    output_files: list[FileMeta] = Field(default_factory=list)
    output_text: str = ""
    extensions: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None
    timeout_sec: int = 300
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class SendMessageResponse(BaseModel):
    user_message: MessageResponse
    assistant_message: MessageResponse
    task: TaskResponse


class TaskHttpTokenEvent(BaseModel):
    delta: str
    seq: Optional[int] = None


class TaskHttpCompleteRequest(BaseModel):
    content: str = ""
    attachments: list[str] = Field(default_factory=list)
    error: Optional[str] = None


# ---------- System Config Models ----------

class SystemConfigUpdate(BaseModel):
    server_name: Optional[str] = None
    default_timeout_sec: Optional[int] = Field(default=None, ge=5, le=3600)
    max_upload_mb: Optional[int] = Field(default=None, ge=1, le=500)
    default_agent_key_id: Optional[str] = None
    stream_flush_ms: Optional[int] = Field(default=None, ge=0, le=1000)
    allow_http_pull: Optional[bool] = None


# ---------- Extension Models (MCP / Sandbox / Compute) ----------

ExtensionKind = Literal["mcp", "sandbox", "compute"]


class ExtensionCreate(BaseModel):
    kind: ExtensionKind
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    endpoint: str = Field(default="", max_length=500)
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class ExtensionUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=500)
    endpoint: Optional[str] = Field(default=None, max_length=500)
    enabled: Optional[bool] = None
    config: Optional[dict[str, Any]] = None


class ExtensionResponse(BaseModel):
    id: str
    kind: ExtensionKind
    name: str
    description: str
    endpoint: str
    enabled: bool
    config: dict[str, Any] = Field(default_factory=dict)
    health_status: str
    last_checked_at: Optional[str] = None
    created_at: str
    updated_at: str


def model_to_dict(obj: BaseModel, **kwargs: Any) -> dict[str, Any]:
    """Compatibility helper supporting both Pydantic v1 (.dict) and v2 (.model_dump)."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(**kwargs)
    return obj.dict(**kwargs)
