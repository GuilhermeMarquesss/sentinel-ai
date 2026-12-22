import asyncio

from mcp.shared.memory import create_connected_server_and_client_session

from app.tools.contracts import Call, Proposal, Supplier
from app.tools.server import server


class InvalidResult(Exception):
    pass


async def exchange(call: Call) -> dict:
    async with create_connected_server_and_client_session(server) as client:
        response = await client.call_tool(
            call.name, {"request": call.arguments.model_dump()}
        )
    if response.isError or response.structuredContent is None:
        raise InvalidResult
    return response.structuredContent


async def invoke(call: Call, timeout: float = 3.0) -> dict:
    async with asyncio.timeout(timeout):
        raw = await exchange(call)
    schema = Supplier if call.name == "lookup_supplier" else Proposal
    result = schema.model_validate(raw).model_dump()
    if any(result[key] != value for key, value in call.arguments.model_dump().items()):
        raise InvalidResult
    return result
