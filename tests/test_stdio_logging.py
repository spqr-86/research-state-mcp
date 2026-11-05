"""MCP stdout must contain protocol messages only, never structlog output."""

# ANCHOR: stdio entrypoint with fake MCP run -> protocol stdout stays clean.

import structlog

from research_state import server


def test_stdio_entry_logs_to_stderr(monkeypatch, capsys):
    monkeypatch.setattr(server.mcp, 'run', lambda: server.log.info('synthetic.tool.event'))
    try:
        server.run()
        captured = capsys.readouterr()
        assert captured.out == ''
        assert 'server.start' in captured.err
        assert 'synthetic.tool.event' in captured.err
    finally:
        structlog.reset_defaults()
