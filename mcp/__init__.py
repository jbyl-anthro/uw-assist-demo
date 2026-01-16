"""
MCP (Model Context Protocol) Integration Layer
==============================================

Provides standardized connections to enterprise systems.
For demo purposes, includes mock implementations.
"""

from .mock_servers import (
    MockMCPConnections,
    MockPolicyAdminMCP,
    MockDocumentStoreMCP,
    MockComplianceMCP,
    MockBrokerCommsMCP,
)

__all__ = [
    "MockMCPConnections",
    "MockPolicyAdminMCP",
    "MockDocumentStoreMCP",
    "MockComplianceMCP",
    "MockBrokerCommsMCP",
]
