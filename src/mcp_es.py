from mcp.server.fastmcp import FastMCP
from config import MCP_HOST, MCP_PORT, ES_TRANSPORT
import logging, os, sys

# Basic logging configuration
_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
# For MCP stdio transport, NEVER write logs to stdout (reserved for protocol JSON)
_is_stdio = str(ES_TRANSPORT).lower() == "stdio"
_stream = sys.stderr if _is_stdio else sys.stdout
logging.basicConfig(
    level=_LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    handlers=[logging.StreamHandler(_stream)],
    force=True,
)

# Tools implemented in separate modules
from mcp_tools.es_visualization import plot_kibana_panel as _plot_kibana_panel
from mcp_tools.es_logs import get_surrounding_logs as _get_surrounding_logs
from mcp_tools.es_logs_detail import view_logs_detail as _view_logs_detail

mcp = FastMCP("ES Tools", host=MCP_HOST, port=MCP_PORT)

# Register tools with FastMCP
plot_kibana_panel = mcp.tool(name="get_kibana_graph")(_plot_kibana_panel)
view_logs_detail = mcp.tool(name="get_logs_detail")(_view_logs_detail)
get_surrounding_logs = mcp.tool(name="get_surrounding_logs")(_get_surrounding_logs)


if __name__ == "__main__":
    logger = logging.getLogger(__name__)
    logger.info("Starting MCP ES Tools on %s:%s with transport=%s", MCP_HOST, MCP_PORT, ES_TRANSPORT)
    mcp.run(transport=ES_TRANSPORT)
