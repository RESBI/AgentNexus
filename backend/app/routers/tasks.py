from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from ..dependencies import AppContainer, get_container, require_agent_key
from ..models import TaskHttpCompleteRequest, TaskHttpTokenEvent, TaskResponse

router = APIRouter(tags=["Tasks & Agent HTTP Pull"])


@router.get("/api/v1/tasks", response_model=list[TaskResponse])
def list_tasks(
    session_id: Optional[str] = None,
    agent_key_id: Optional[str] = None,
    limit: int = 100,
    container: AppContainer = Depends(get_container),
):
    return container.tasks.list_tasks(session_id=session_id, agent_key_id=agent_key_id, limit=limit)


@router.get("/api/v1/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: str, container: AppContainer = Depends(get_container)):
    task = container.tasks.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@router.post("/api/v1/tasks/{task_id}/cancel", response_model=TaskResponse)
async def cancel_task(task_id: str, container: AppContainer = Depends(get_container)):
    task = await container.tasks.cancel_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


# ---------- HTTP Pull Fallback for Agents ----------

@router.get("/api/v1/agent/tasks/pull")
async def agent_pull_task(
    agent_key: dict = Depends(require_agent_key),
    container: AppContainer = Depends(get_container),
):
    cfg = container.db.get_config()
    if not cfg.get("allow_http_pull", True):
        raise HTTPException(status_code=403, detail="HTTP pull mode is disabled by server configuration")
    task_payload = await container.tasks.pull_next_task_http(agent_key["id"])
    return {"task": task_payload}


@router.post("/api/v1/agent/tasks/{task_id}/token")
async def agent_push_token_http(
    task_id: str,
    body: TaskHttpTokenEvent,
    agent_key: dict = Depends(require_agent_key),
    container: AppContainer = Depends(get_container),
):
    await container.tasks.handle_task_token(agent_key["id"], task_id, body.delta, body.seq)
    return {"ok": True}


@router.post("/api/v1/agent/tasks/{task_id}/complete", response_model=TaskResponse)
async def agent_complete_task_http(
    task_id: str,
    body: TaskHttpCompleteRequest,
    agent_key: dict = Depends(require_agent_key),
    container: AppContainer = Depends(get_container),
):
    if body.error:
        res = await container.tasks.handle_task_error(agent_key["id"], task_id, body.error)
    else:
        res = await container.tasks.handle_task_complete(
            agent_key["id"], task_id, content=body.content, attachment_ids=body.attachments
        )
    if not res:
        raise HTTPException(status_code=404, detail="Task not found")
    return res
