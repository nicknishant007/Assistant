from typing import Any

from services.notion.notion_service import (
    create_notion_comment,
    create_notion_pages,
    fetch_notion,
    get_notion_comments,
    get_notion_tool_access,
    query_notion_data_source,
    search_notion,
    update_notion_page,
)


async def notion_get_tool_access_tool(
    user_id: str,
    tool_names: list[str] | None = None,
):
    return await get_notion_tool_access(user_id=user_id, tool_names=tool_names)


async def notion_search_tool(
    user_id: str,
    query: str,
    query_type: str | None = None,
    data_source_url: str | None = None,
    page_url: str | None = None,
    teamspace_id: str | None = None,
    filters: dict[str, Any] | None = None,
    sort: dict[str, Any] | None = None,
    page_size: int = 10,
    max_highlight_length: int = 200,
):
    return await search_notion(
        user_id=user_id,
        query=query,
        query_type=query_type,
        data_source_url=data_source_url,
        page_url=page_url,
        teamspace_id=teamspace_id,
        filters=filters,
        sort=sort,
        page_size=page_size,
        max_highlight_length=max_highlight_length,
    )


async def notion_fetch_tool(
    user_id: str,
    id: str,
    include_transcript: bool | None = None,
    include_discussions: bool | None = None,
):
    return await fetch_notion(
        user_id=user_id,
        id=id,
        include_transcript=include_transcript,
        include_discussions=include_discussions,
    )


async def notion_create_pages_tool(
    user_id: str,
    pages: list[dict[str, Any]],
    parent: dict[str, Any] | None = None,
    creation_mode: str | None = None,
    allow_async: bool | None = None,
):
    return await create_notion_pages(
        user_id=user_id,
        pages=pages,
        parent=parent,
        creation_mode=creation_mode,
        allow_async=allow_async,
    )


async def notion_update_page_tool(
    user_id: str,
    page_id: str,
    command: str,
    properties: dict[str, Any] | None = None,
    new_str: str | None = None,
    content: str | None = None,
    content_updates: list[dict[str, Any]] | None = None,
    position: str | None = None,
    template_id: str | None = None,
    verification_status: str | None = None,
    verification_expiry_days: int | None = None,
):
    return await update_notion_page(
        user_id=user_id,
        page_id=page_id,
        command=command,
        properties=properties,
        new_str=new_str,
        content=content,
        content_updates=content_updates,
        position=position,
        template_id=template_id,
        verification_status=verification_status,
        verification_expiry_days=verification_expiry_days,
    )


async def notion_query_data_source_tool(user_id: str, data: dict[str, Any]):
    return await query_notion_data_source(user_id=user_id, data=data)


async def notion_create_comment_tool(
    user_id: str,
    page_id: str,
    markdown: str | None = None,
    rich_text: list[dict[str, Any]] | None = None,
    discussion_id: str | None = None,
    selection_with_ellipsis: str | None = None,
):
    return await create_notion_comment(
        user_id=user_id,
        page_id=page_id,
        markdown=markdown,
        rich_text=rich_text,
        discussion_id=discussion_id,
        selection_with_ellipsis=selection_with_ellipsis,
    )


async def notion_get_comments_tool(
    user_id: str,
    page_id: str,
    include_resolved: bool = False,
    include_all_blocks: bool = False,
    discussion_id: str | None = None,
):
    return await get_notion_comments(
        user_id=user_id,
        page_id=page_id,
        include_resolved=include_resolved,
        include_all_blocks=include_all_blocks,
        discussion_id=discussion_id,
    )
