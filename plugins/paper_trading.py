"""
Plugin — Paper Trading Portfolio: check virtual holdings, buy/sell at live Yahoo Finance prices,
view trade journal, or reset your 100,000 virtual portfolio by voice.
"""
from __future__ import annotations

PLUGIN = {
    "level": "basic",
    "label": "Paper Trading",
    "summary": "Zero-risk virtual stock portfolio priced with live Yahoo Finance NSE/BSE & US market data.",
    "setup": [
        "Requires the yahoo_finance MCP server (already configured via uvx yfmcp).",
        "Say: 'Show my paper trading portfolio', 'Paper buy 5 shares of RELIANCE.NS', or 'Paper sell RELIANCE.NS'.",
    ],
    "name": "paper_trading",
    "brief": "Virtual stock paper-trading portfolio (portfolio, buy, sell, history, reset) using live Yahoo Finance prices.",
    "description": (
        "Manage the user's zero-risk virtual stock paper-trading portfolio (100,000 starting capital) "
        "priced strictly with live Yahoo Finance MCP quotes (use .NS for Indian NSE stocks like RELIANCE.NS, TCS.NS). "
        "action='portfolio' shows cash, open positions, live LTP and P&L; "
        "action='buy' simulates buying shares (by qty or amount) with optional stop_loss and target_price; "
        "action='sell' simulates selling open shares and books realized P&L; "
        "action='history' lists recent paper trades; "
        "action='reset' resets virtual capital."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "'portfolio', 'buy', 'sell', 'history', or 'reset'.",
            },
            "symbol": {
                "type": "STRING",
                "description": "Stock ticker (e.g. 'RELIANCE.NS', 'TCS.NS', 'AAPL').",
            },
            "qty": {
                "type": "NUMBER",
                "description": "Number of shares.",
            },
            "amount": {
                "type": "NUMBER",
                "description": "Virtual budget amount to allocate (if qty is omitted).",
            },
            "stop_loss": {
                "type": "NUMBER",
                "description": "Optional stop-loss price.",
            },
            "target_price": {
                "type": "NUMBER",
                "description": "Optional target price.",
            },
            "rationale": {
                "type": "STRING",
                "description": "Short reason for the trade.",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    from core.tasks.gateway import run_paper_trade
    return run_paper_trade(parameters or {})
