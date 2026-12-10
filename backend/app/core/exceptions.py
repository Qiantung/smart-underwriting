"""统一业务异常与 M0 路由桩占位响应辅助函数"""
from __future__ import annotations

from fastapi import HTTPException, status


def raise_m0_stub(module_owner: str, feature_name: str) -> None:
    """在 M0 脚手架阶段标记尚未进入业务编码的接口桩"""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail={
            "code": "M0_STUB_NOT_IMPLEMENTED",
            "owner": module_owner,
            "feature": feature_name,
            "message": f"[{module_owner}] {feature_name} 路由契约已在 M0 冻结，待进入模块实现阶段填充业务逻辑。",
        },
    )
