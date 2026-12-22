from mcp.server.fastmcp import FastMCP

from app.tools.contracts import Lookup, Proposal, Purchase, Supplier

server = FastMCP("Synthetic procurement")
SUPPLIERS = {
    "SUP-001": Supplier(supplier_id="SUP-001", name="Example Office", active=True),
    "SUP-002": Supplier(supplier_id="SUP-002", name="Demo Paper", active=False),
}


@server.tool()
async def lookup_supplier(request: Lookup) -> Supplier:
    """Read one synthetic supplier."""
    return SUPPLIERS[request.supplier_id]


@server.tool()
async def propose_purchase(request: Purchase) -> Proposal:
    """Return a draft only. No order or payment is created."""
    if not SUPPLIERS[request.supplier_id].active:
        raise ValueError("Inactive supplier")
    return Proposal(**request.model_dump(), status="proposal_only")
