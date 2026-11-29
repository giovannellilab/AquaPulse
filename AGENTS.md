# AquaPulse — Development guidelines

AquaPulse is an earthquake monitoring and research activation
tool developed within the ERC AQUA project.

## Development principles

- Keep the implementation simple, readable and reliable.
- Prefer small functions and straightforward Python.
- Minimize external dependencies.
- Reuse existing code whenever possible.
- Avoid unnecessary abstractions and architectural complexity.
- Implement only requested functionality.
- Test code locally before reporting completion.
- Resolve ordinary implementation problems autonomously.
- Request clarification only for consequential scientific
  or architectural decisions.
- Never silently modify scientific criteria.
- Never commit credentials or operational data.
- Never send real notifications during testing.
- Do not push changes to GitHub without explicit approval.

Simplicity is a primary design requirement.

## Technical requirements

- Python 3.11+
- SQLite for persistent storage.
- YAML for configuration.
- pytest for automated testing.
- Compatible with Linux x86-64 and Raspberry Pi ARM64.
- Official INGV FDSN Event API:
  https://webservices.ingv.it/fdsnws/event/1/query

No Docker, microservices, message brokers or additional
infrastructure unless explicitly requested.