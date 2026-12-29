from agent.state import AgentState

from langsmith import traceable


# ==========================================
# READ-ONLY TOOLS
# ==========================================

# Only these tools are eligible for automatic
# workflow replanning after validation failure.

READ_ONLY_TOOLS = {

    # Calendar read operations

    "get_events",
    "find_event_by_title",
    "find_free_slots",
    "choose_best_slot",
    "find_next_available_day",

    # Notion read operations

    "notion_get_tool_access",
    "notion_search",
    "notion_fetch",
    "notion_query_data_source",
    "notion_get_comments",
}


# ==========================================
# MUTATION TOOLS
# ==========================================

MUTATION_TOOLS = {

    # Calendar mutations

    "schedule_task_auto",
    "schedule_task_fixed_time",
    "reschedule_event",
    "delete_task",

    # Notion mutations

    "notion_create_pages",
    "notion_update_page",
    "notion_create_comment",
}


# ==========================================
# REQUIRED MUTATION RESULT FIELDS
# ==========================================

MUTATION_REQUIRED_FIELDS = {

    "schedule_task_auto": [
        "event"
    ],

    "schedule_task_fixed_time": [
        "event"
    ],

    "reschedule_event": [
        "event"
    ],

    "delete_task": [
        "event_id"
    ],
}


# ==========================================
# CHECK TOOL RESULT FOR FAILURE
# ==========================================

def result_has_failed(result) -> bool:

    if result is None:

        return True

    if isinstance(result, dict):

        if result.get("success") is False:

            return True

        if result.get("is_error") is True:

            return True

        if result.get("error"):

            return True

        status = result.get("status")

        if isinstance(status, str):

            if status.lower() in {
                "failed",
                "failure",
                "error",
            }:

                return True

    return False


# ==========================================
# VALIDATE REQUIRED RESULT FIELDS
# ==========================================

def validate_required_fields(
    result,
    required_fields
):

    if not isinstance(result, dict):

        return False, (
            "Tool result is not a valid object."
        )

    for field in required_fields:

        value = result.get(field)

        if value is None:

            return False, (
                f"Required result field "
                f"'{field}' is missing."
            )

        if value == "":

            return False, (
                f"Required result field "
                f"'{field}' is empty."
            )

    return True, None


# ==========================================
# VALIDATOR AGENT
# ==========================================

@traceable(name="validator")
def validator_agent(
    state: AgentState
) -> AgentState:

    validation_result = {
        "success": True,
        "validated_steps": [],
        "failed_step": None,
        "message": "Validation passed"
    }

    workflow = state.workflow


    # ======================================
    # STEP 1: VALIDATE WORKFLOW EXISTENCE
    # ======================================

    if not workflow:

        validation_result = {
            "success": False,
            "validated_steps": [],
            "failed_step": None,
            "message": "No workflow found"
        }

        state.validation_result = validation_result

        state.error = validation_result["message"]

        state.next_step = "response"

        state.next_agent = "response"

        return state


    # ======================================
    # STEP 2: VALIDATE EACH WORKFLOW STEP
    # ======================================

    for step in workflow:

        step_id = step.get("id")

        tool_name = step.get("tool")


        # Check workflow structure.

        if not step_id or not tool_name:

            validation_result.update({
                "success": False,
                "failed_step": step_id,
                "message": (
                    "Workflow contains an invalid step."
                )
            })

            break


        # ==================================
        # CHECK EXECUTION STATUS
        # ==================================

        step_status = state.step_status.get(
            step_id
        )

        if step_status == "failed":

            validation_result.update({
                "success": False,
                "failed_step": step_id,
                "message": (
                    f"Execution failed for {step_id}."
                )
            })

            break


        # ==================================
        # CHECK RESULT EXISTENCE
        # ==================================

        result = state.step_results.get(
            step_id
        )

        if result is None:

            validation_result.update({
                "success": False,
                "failed_step": step_id,
                "message": (
                    f"No result found for {step_id}"
                )
            })

            break


        # ==================================
        # CHECK TOOL FAILURE
        # ==================================

        if result_has_failed(result):

            validation_result.update({
                "success": False,
                "failed_step": step_id,
                "message": (
                    f"Tool execution failed for "
                    f"{tool_name}"
                )
            })

            break


        # ==================================
        # VALIDATE MUTATION RESULTS
        # ==================================

        if tool_name in MUTATION_TOOLS:

            required_fields = (
                MUTATION_REQUIRED_FIELDS.get(
                    tool_name
                )
            )

            if required_fields:

                valid, message = (
                    validate_required_fields(
                        result,
                        required_fields
                    )
                )

                if not valid:

                    validation_result.update({
                        "success": False,
                        "failed_step": step_id,
                        "message": (
                            f"{tool_name}: {message}"
                        )
                    })

                    break


        # ==================================
        # PRESERVE VALIDATED STEPS
        # ==================================

        validation_result[
            "validated_steps"
        ].append(step_id)


    state.validation_result = validation_result


    # ======================================
    # STEP 3: SUCCESSFUL VALIDATION
    # ======================================

    if validation_result["success"]:

        state.error = None

        state.next_step = "response"

        state.next_agent = "response"

        return state


    # ======================================
    # STEP 4: VALIDATION FAILURE
    # ======================================

    state.error = validation_result["message"]

    # ======================================
    # PRESERVE PREVIOUS WORKFLOW HISTORY
    # ======================================

    state.plan_history = [
        *state.plan_history,
        {
            "attempt": state.retry_count + 1,
            "planner": state.selected_planner,

            "workflow": [
                {
                    "id": step.get("id"),
                    "tool": step.get("tool"),

                    "parameter_names": list(
                        step.get("params", {})
                    ),

                    "status": state.step_status.get(
                        step.get("id"),
                        "pending"
                    ),
                }
                for step in workflow
            ],

            "failed_step": validation_result[
                "failed_step"
            ],

            "message": validation_result[
                "message"
            ],
        }
    ]


    # ======================================
    # STEP 5: CHECK REPLAN SAFETY
    # ======================================

    # Automatically replan only if every tool
    # belongs to the read-only allowlist.

    can_replan = all(
        step.get("tool") in READ_ONLY_TOOLS
        for step in workflow
    )


    # ======================================
    # STEP 6: PREVENT UNSAFE REPLANNING
    # ======================================

    if not can_replan:

        state.final_response = (
            "I couldn't verify the whole request. "
            "Some changes may already have been made. "
            "Please check the affected items before "
            "trying again."
        )

        state.next_step = "END"

        state.next_agent = "END"

        return state


    # ======================================
    # STEP 7: READ-ONLY WORKFLOW RETRY
    # ======================================

    state.retry_count += 1

    if state.retry_count < state.max_retries:

        # Clear previous execution data.
        state.step_results = {}
        state.step_status = {}

        # Reset workflow execution.
        state.current_workflow_step = 0
        state.workflow = []
        state.plan = None

        # Reset current tool information.
        state.selected_tool = None
        state.tool_input = None
        state.tool_output = None

        state.error = None

        # Preserve existing routing.
        state.next_step = "planner"
        state.next_agent = "planner"

        return state
    # ======================================
    # STEP 8: MAXIMUM RETRIES REACHED
    # ======================================

    state.next_step = "response"

    state.next_agent = "response"

    return state