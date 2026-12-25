from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)
from datetime import datetime, timedelta
from fastapi.responses import RedirectResponse
from dependencies.auth import UserIdentity, get_async_current_user
from config.settings import settings
from services.integration_service import (
    async_upsert_integration,
    async_get_integration,
    async_disconnect_integration,
)
from services.notion.oauth import (
    discover_mcp_oauth,
    generate_pkce,
    generate_state,
    register_mcp_client,
    build_authorization_url,
    exchange_code_for_tokens,
)
from services.notion.notion_service import _get_notion_client


router = APIRouter(
    prefix="/api/notion",
    tags=["Notion"],
)


# =========================================================
# COOKIE HELPERS
# =========================================================

def _oauth_cookie_options():
    """
    Production HTTPS:
        secure=True

    Local development:
        secure=False
    """

    return {
        "max_age": 600,
        "httponly": True,
        "secure": (
            settings.NOTION_REDIRECT_URI
            .startswith("https://")
        ),
        "samesite": "lax",
        "path": "/api/notion",
    }


# =========================================================
# START NOTION OAUTH
# =========================================================

@router.get("/login")
async def login_notion(
    request: Request,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Start the hosted Notion MCP OAuth flow.

    Flow:

        Discover OAuth
            ↓
        Generate PKCE
            ↓
        Register MCP client
            ↓
        Get client_id
            ↓
        Build authorize URL
            ↓
        Redirect to Notion
    """

    try:

        # -------------------------------------------------
        # 1. Discover OAuth metadata
        # -------------------------------------------------

        metadata = await discover_mcp_oauth()

        # -------------------------------------------------
        # 2. Generate PKCE
        # -------------------------------------------------

        (
            code_verifier,
            code_challenge,
        ) = generate_pkce()

        # -------------------------------------------------
        # 3. Generate OAuth state
        # -------------------------------------------------

        state = generate_state()

        # -------------------------------------------------
        # 4. Dynamically register NuroFlow
        # -------------------------------------------------

        credentials = await register_mcp_client(
            metadata=metadata,
            redirect_uri=(
                settings.NOTION_REDIRECT_URI
            ),
        )

        client_id = credentials.get(
            "client_id"
        )

        if not client_id:

            raise RuntimeError(
                "Notion MCP registration did not "
                "return a client_id."
            )

        # -------------------------------------------------
        # 5. Build authorization URL
        # -------------------------------------------------

        authorization_url = (
            build_authorization_url(
                metadata=metadata,
                client_id=client_id,
                redirect_uri=(
                    settings.NOTION_REDIRECT_URI
                ),
                code_challenge=(
                    code_challenge
                ),
                state=state,
            )
        )

        # -------------------------------------------------
        # 6. Redirect user to Notion
        # -------------------------------------------------

        response = RedirectResponse(
            url=authorization_url,
            status_code=302,
        )

        cookie_options = (
            _oauth_cookie_options()
        )

        # -------------------------------------------------
        # 7. Store OAuth transaction state
        # -------------------------------------------------

        response.set_cookie(
            key="notion_oauth_state",
            value=state,
            **cookie_options,
        )

        response.set_cookie(
            key="notion_code_verifier",
            value=code_verifier,
            **cookie_options,
        )

        # client_id is not a user secret, but keeping it
        # HttpOnly prevents frontend JavaScript from
        # accessing the OAuth transaction data.
        response.set_cookie(
            key="notion_oauth_client_id",
            value=client_id,
            **cookie_options,
        )

        return response

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=(
                f"Failed to start Notion OAuth: "
                f"{str(e)}"
            ),
        )


# =========================================================
# NOTION OAUTH CALLBACK
# =========================================================

@router.get("/callback")
async def callback_notion(
    request: Request,
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Complete the Notion MCP OAuth flow.

    Flow:

        Callback
            ↓
        Validate state
            ↓
        Read PKCE verifier
            ↓
        Read registered client_id
            ↓
        Discover OAuth metadata
            ↓
        Exchange authorization code
            ↓
        Store user's Notion tokens
            ↓
        Redirect to frontend
    """

    # -----------------------------------------------------
    # 1. Read callback parameters
    # -----------------------------------------------------

    code = request.query_params.get(
        "code"
    )

    returned_state = (
        request.query_params.get(
            "state"
        )
    )

    oauth_error = (
        request.query_params.get(
            "error"
        )
    )

    error_description = (
        request.query_params.get(
            "error_description"
        )
    )

    if oauth_error:

        raise HTTPException(
            status_code=400,
            detail=(
                f"Notion OAuth failed: "
                f"{oauth_error} "
                f"{error_description or ''}"
            ),
        )

    if not code:

        raise HTTPException(
            status_code=400,
            detail=(
                "Authorization code missing."
            ),
        )

    if not returned_state:

        raise HTTPException(
            status_code=400,
            detail=(
                "OAuth state missing."
            ),
        )

    # -----------------------------------------------------
    # 2. Read OAuth transaction cookies
    # -----------------------------------------------------

    stored_state = (
        request.cookies.get(
            "notion_oauth_state"
        )
    )

    code_verifier = (
        request.cookies.get(
            "notion_code_verifier"
        )
    )

    client_id = (
        request.cookies.get(
            "notion_oauth_client_id"
        )
    )

    if not stored_state:

        raise HTTPException(
            status_code=400,
            detail=(
                "OAuth state cookie missing."
            ),
        )

    if not code_verifier:

        raise HTTPException(
            status_code=400,
            detail=(
                "PKCE code verifier missing."
            ),
        )

    if not client_id:

        raise HTTPException(
            status_code=400,
            detail=(
                "Registered Notion MCP client_id "
                "is missing."
            ),
        )

    # -----------------------------------------------------
    # 3. Validate OAuth state
    # -----------------------------------------------------

    if returned_state != stored_state:

        raise HTTPException(
            status_code=400,
            detail=(
                "Invalid OAuth state."
            ),
        )

    # -----------------------------------------------------
    # 4. Discover OAuth metadata again
    # -----------------------------------------------------

    try:

        metadata = await discover_mcp_oauth()

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=(
                f"Failed to rediscover Notion OAuth "
                f"metadata: {str(e)}"
            ),
        )

    # -----------------------------------------------------
    # 5. Exchange authorization code
    # -----------------------------------------------------

    try:

        tokens = (
            await exchange_code_for_tokens(
                metadata=metadata,
                code=code,
                code_verifier=code_verifier,
                client_id=client_id,
                redirect_uri=(
                    settings.NOTION_REDIRECT_URI
                ),
                client_secret=None,
            )
        )

    except Exception as e:

        raise HTTPException(
            status_code=400,
            detail=(
                f"Notion token exchange failed: "
                f"{str(e)}"
            ),
        )

    # -----------------------------------------------------
    # 6. Extract tokens
    # -----------------------------------------------------

    notion_access_token = tokens.get("access_token")
    notion_refresh_token = tokens.get("refresh_token")

    if not notion_access_token:
        raise HTTPException(
            status_code=400,
            detail="Notion access token missing from token response.",
        )

    # NEW: compute expiry from expires_in (seconds), if Notion returns one
    expires_in = tokens.get("expires_in")
    token_expires_at = (
        datetime.utcnow() + timedelta(seconds=int(expires_in))
        if expires_in is not None
        else None
    )
    # -----------------------------------------------------
    # 7. Save user's Notion integration
    # -----------------------------------------------------

    try:
        await async_upsert_integration(
                user_id=current_user.id,
                provider="notion",
                access_token=notion_access_token,
                refresh_token=notion_refresh_token,
                client_id=client_id,               
                expires_at=token_expires_at,       
            )

    except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to save Notion integration: {str(e)}",
            )

    # -----------------------------------------------------
    # 8. Redirect back to frontend
    # -----------------------------------------------------

    response = RedirectResponse(
        url=(
            f"{settings.FRONTEND_URL}"
            "/home"
        ),
        status_code=302,
    )

    # -----------------------------------------------------
    # 9. Remove temporary OAuth cookies
    # -----------------------------------------------------

    response.delete_cookie(
        key="notion_oauth_state",
        path="/api/notion",
    )

    response.delete_cookie(
        key="notion_code_verifier",
        path="/api/notion",
    )

    response.delete_cookie(
        key="notion_oauth_client_id",
        path="/api/notion",
    )

    return response


# =========================================================
# CONNECTION STATUS
# =========================================================

@router.get("/connection")
async def notion_connection(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Return the current user's Notion connection state.
    """

    integration = await async_get_integration(current_user.id, "notion")

    if not integration:

        return {
            "connected": False,
            "provider": "notion",
        }

    return {
        "connected": integration.connected,
        "provider": integration.provider,
    }


# =========================================================
# DISCONNECT
# =========================================================

@router.post("/disconnect")
async def disconnect_notion(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Disconnect the current user's Notion integration.
    """

    integration = await async_get_integration(current_user.id, "notion")

    if (
        not integration
        or not integration.connected
    ):

        return {
            "connected": False,
            "provider": "notion",
        }

    await async_disconnect_integration(current_user.id, "notion")

    return {
        "connected": False,
        "provider": "notion",
    }


# =========================================================
# LIST MCP TOOLS
# =========================================================

@router.get("/tools")
async def list_notion_tools(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    List tools available from the hosted Notion MCP.
    """

    try:
        client = await _get_notion_client(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    result = await client.list_tools()

    tools = []

    for tool in result.tools:

        if hasattr(
            tool,
            "model_dump",
        ):

            tools.append(
                tool.model_dump()
            )

        else:

            tools.append(
                {
                    "name": tool.name,
                    "description": (
                        tool.description
                    ),
                    "inputSchema": (
                        tool.inputSchema
                    ),
                }
            )

    return {
        "count": len(tools),
        "tools": tools,
    }


# =========================================================
# TEST TOOL ACCESS
# =========================================================

@router.get("/test-tool-access")
async def test_tool_access(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Directly test the notion-get-tool-access MCP tool.
    """

    try:
        client = await _get_notion_client(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    result = await client.call_tool(
        tool_name=(
            "notion-get-tool-access"
        ),
        arguments={},
    )

    if hasattr(
        result,
        "model_dump",
    ):

        return result.model_dump()

    return {
        "result": str(result)
    }


# =========================================================
# TEST SEARCH
# =========================================================

@router.get("/test-search")
async def test_notion_search(
    current_user: UserIdentity = Depends(get_async_current_user),
):
    """
    Directly test the notion-search MCP tool.
    """

    try:
        client = await _get_notion_client(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    result = await client.call_tool(
        tool_name="notion-search",
        arguments={
            "query": "project",
        },
    )

    if hasattr(
        result,
        "model_dump",
    ):

        return result.model_dump()

    return {
        "result": str(result)
    }
