from inspect import signature


# ==========================================
# VALIDATE PLANNER OUTPUT
# ==========================================

def check_plan(
    plan,
    tools=None,
):

    # ======================================
    # VALIDATE JSON OBJECT
    # ======================================

    if not isinstance(plan, dict):

        raise ValueError(
            "Expected a JSON object"
        )

    # ======================================
    # VALIDATE COMMON PLANNER FIELDS
    # ======================================

    for key in (
        "goal",
        "selected_planner",
        "next_agent",
        "pending_question",
        "approval_message",
        "final_response",
    ):

        if (
            plan.get(key) is not None
            and not isinstance(plan[key], str)
        ):

            raise ValueError(
                f"Invalid {key}"
            )

    # Main planner does not execute tools.
    if tools is None:
        return

    # ======================================
    # VALIDATE APPROVAL FLAG
    # ======================================

    if (
        "approval_required" in plan
        and not isinstance(
            plan["approval_required"],
            bool
        )
    ):

        raise ValueError(
            "Invalid approval flag"
        )

    # Clarification requires no execution.
    if plan.get("pending_question"):

        plan["workflow"] = []

        return

    # ======================================
    # VALIDATE WORKFLOW
    # ======================================

    steps = plan.get(
        "workflow",
        []
    )

    if not isinstance(steps, list):

        raise ValueError(
            "Expected a workflow list"
        )

    seen = set()

    # ======================================
    # VALIDATE INDIVIDUAL STEPS
    # ======================================

    for step in steps:

        if not isinstance(step, dict):

            raise ValueError(
                "Invalid workflow step"
            )

        step_id = step.get("id")

        tool_name = step.get("tool")

        params = step.get(
            "params",
            {}
        )

        # ==================================
        # VALIDATE STEP ID
        # ==================================

        if (
            not isinstance(step_id, str)
            or not step_id.strip()
            or step_id in seen
        ):

            raise ValueError(
                "Missing or duplicate step ID"
            )

        seen.add(step_id)

        # ==================================
        # VALIDATE TOOL NAME
        # ==================================

        if (
            not isinstance(tool_name, str)
            or tool_name not in tools
        ):

            raise ValueError(
                "Unknown tool"
            )

        # ==================================
        # VALIDATE TOOL PARAMETERS
        # ==================================

        if (
            not isinstance(params, dict)
            or "user_id" in params
        ):

            raise ValueError(
                "Invalid tool parameters"
            )

        # ==================================
        # VALIDATE FUNCTION SIGNATURE
        # ==================================

        signature(
            tools[tool_name]["function"]
        ).bind(
            user_id=None,
            **params
        )