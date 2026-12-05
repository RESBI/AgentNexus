from fastapi import APIRouter, Depends

from ..dependencies import AppContainer, get_container
from ..models import SystemConfigUpdate, model_to_dict

router = APIRouter(prefix="/api/v1/config", tags=["System Config"])


@router.get("")
def get_system_config(container: AppContainer = Depends(get_container)):
    return container.db.get_config()


@router.put("")
def update_system_config(body: SystemConfigUpdate, container: AppContainer = Depends(get_container)):
    updates = {k: v for k, v in model_to_dict(body, exclude_unset=True).items()}
    if not updates:
        return container.db.get_config()
    return container.db.update_config(updates)
