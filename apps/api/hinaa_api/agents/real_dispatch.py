"""Registered tools dispatched through AgentRuntime; unknown capabilities remain simulated."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from ..agent.contracts import AgentPlan, PlanStep, OperationType, StepState, RunStatus
from ..agent.tool_execution import classify, invoke_registered
from ..tools.registry import registry
from ..tools import policy
from ..errors import HinaaError


class SupervisorToolDispatch:
    aliases = {"sandbox_read": "file_read", "sandbox_write": "file_write"}

    def __init__(self, runtime, settings, approvals, task_store):
        self.runtime = runtime
        self.settings = settings
        self.approvals = approvals
        self.tasks = task_store

    def supports(self, name):
        return registry.get_tool(self.aliases.get(name, name)) is not None

    def __call__(self, task_id, node, tool, arguments, approval_id=None):
        actual = self.aliases.get(tool, tool)
        if not self.supports(tool):
            return None

        async def execute():
            task = self.tasks.get_task(task_id)
            if task is None:
                raise HinaaError("TASK_NOT_FOUND", "Task missing.", 404)
            args = dict(arguments)
            if "path" in args and "file_path" not in args:
                args["file_path"] = args.pop("path")
            tier, args = classify(actual, args, self.settings)
            verdict = policy.decide(actual, self.settings, policy._request_host.get())
            if not verdict.permitted:
                raise HinaaError(verdict.code, verdict.message, 403)
            run = self.runtime.get_run(task_id, task.user_id)
            if run is None:
                run = self.runtime.create_run(task.goal, task.user_id, run_id=task_id)
            plan = self.runtime.get_plan(task_id)
            if plan is None:
                plan = AgentPlan(run_id=task_id, goal=task.goal)
                self.runtime.plans[plan.plan_id] = plan
            step = next((step for step in plan.steps if step.step_id == node.node_id), None)
            if step is None:
                step = PlanStep(
                    step_id=node.node_id,
                    plan_id=plan.plan_id,
                    sequence=len(plan.steps),
                    title=node.title,
                    operation_type=OperationType.TOOL,
                    tool_name=actual,
                    tool_parameters=args,
                    maximum_attempts=1,
                )
                plan.steps.append(step)
                self.runtime.persistence.save_plan(plan)
            if tier not in {"read", "write_local"}:
                binding = {"runId": task_id, "stepId": step.step_id, "arguments": args}
                if not approval_id:
                    challenge = self.approvals.issue(
                        user_id=task.user_id, tool_name=actual, parameters=binding, run_id=task_id
                    )
                    self.runtime.effect_store.put_value(
                        "supervisor-approval",
                        challenge.token,
                        {"taskId": task_id, "nodeId": node.node_id, "owner": task.user_id},
                        task_id,
                    )
                    return (
                        128,
                        {
                            "status": "waiting_approval",
                            "approvalId": challenge.token,
                            "simulated": False,
                        },
                        [],
                    )
                ok, reason = self.approvals.redeem(
                    token=approval_id, user_id=task.user_id, tool_name=actual, parameters=binding
                )
                if not ok:
                    raise HinaaError("APPROVAL_DENIED", reason, 403)
            if tier not in {"read", "write_local"}:
                self.runtime.tool_guard.permit(run, step, "supervisor")
            step.status = StepState.RUNNING
            self.runtime.persistence.save_step(step)

            async def invoke():
                return await invoke_registered(actual, args)

            result = await self.runtime.execute_tool_step(run, step, invoke)
            step.result = result
            step.status = StepState.COMPLETED
            self.runtime.persistence.save_step(step)
            failed = isinstance(result, dict) and (
                result.get("error") or result.get("status") in {"failed", "error"}
            )
            paths = [args["file_path"]] if actual == "file_write" and not failed else []
            return (
                (1 if failed else 0),
                {"result": result, "simulated": False, "tool": actual},
                paths,
            )

        try:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(execute())
            # Compatibility with synchronous facade calls from an async caller.
            import contextvars

            context = contextvars.copy_context()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(context.run, asyncio.run, execute()).result()
        except Exception as error:
            return (
                1,
                {
                    "error": str(error),
                    "code": getattr(error, "code", "TOOL_FAILED"),
                    "simulated": False,
                },
                [],
            )
