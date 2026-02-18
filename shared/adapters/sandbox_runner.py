from __future__ import annotations

import time

import httpx

from shared.adapters.base import SandboxRunner
from shared.contracts import SandboxExecutionInput, SandboxExecutionOutput, SandboxExecutionStatus
from shared.errors import ProviderError, ProviderTimeoutError


class E2BSandboxRunner(SandboxRunner):
    def __init__(
        self,
        api_key: str,
        base_url: str,
        timeout_seconds: int = 30,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)

    async def execute(self, request: SandboxExecutionInput) -> SandboxExecutionOutput:
        started = time.time()
        sandbox_id: str | None = None
        try:
            sandbox_id = await self._create_sandbox(request)
            run_data = await self._run_command(sandbox_id, request)
            status = SandboxExecutionStatus.SUCCESS if int(run_data.get("exit_code", 0)) == 0 else SandboxExecutionStatus.FAILED
            return SandboxExecutionOutput(
                status=status,
                stdout=str(run_data.get("stdout", "")),
                stderr=str(run_data.get("stderr", "")),
                artifacts=[str(v) for v in run_data.get("artifacts", [])],
                exit_code=int(run_data.get("exit_code", 0)),
                runtime_ms=int((time.time() - started) * 1000),
            )
        except ProviderTimeoutError:
            return SandboxExecutionOutput(
                status=SandboxExecutionStatus.TIMEOUT,
                stdout="",
                stderr="sandbox timeout",
                exit_code=124,
                runtime_ms=int((time.time() - started) * 1000),
            )
        except Exception as exc:
            return SandboxExecutionOutput(
                status=SandboxExecutionStatus.FAILED,
                stdout="",
                stderr=str(exc),
                exit_code=1,
                runtime_ms=int((time.time() - started) * 1000),
            )
        finally:
            if sandbox_id:
                await self._delete_sandbox(sandbox_id)

    async def _create_sandbox(self, request: SandboxExecutionInput) -> str:
        payload = {
            "metadata": {"task_id": request.task_id},
            "resources": request.resource_limits.model_dump(),
        }
        data = await self._request("POST", "/sandboxes", payload)
        sandbox_id = data.get("id") or data.get("sandbox_id")
        if not sandbox_id:
            raise ProviderError(f"Invalid E2B sandbox creation payload: {data}")
        return str(sandbox_id)

    async def _run_command(self, sandbox_id: str, request: SandboxExecutionInput) -> dict:
        payload = {
            "language": request.language,
            "command": request.code_or_command,
            "timeout_sec": request.timeout_sec,
            "artifacts_expected": request.artifacts_expected,
        }
        return await self._request("POST", f"/sandboxes/{sandbox_id}/commands", payload)

    async def _delete_sandbox(self, sandbox_id: str) -> None:
        try:
            await self._request("DELETE", f"/sandboxes/{sandbox_id}", None)
        except Exception:
            return

    async def _request(self, method: str, path: str, payload: dict | None) -> dict:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = await self._client.request(method, f"{self._base_url}{path}", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("E2B request timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"E2B request failed: {exc}") from exc

        if resp.status_code >= 400:
            raise ProviderError(f"E2B HTTP {resp.status_code}: {resp.text}")

        if not resp.content:
            return {}
        return resp.json()
