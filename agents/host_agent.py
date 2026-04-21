from agents.base_agent import BaseAgent
from python.modules.agent_config import HOST_API_CONFIG, HOST_SYSTEM_PROMPT


class HostAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            config=HOST_API_CONFIG,
            system_prompt=HOST_SYSTEM_PROMPT,
            name="host",
        )

    def get_data_sources(self):
        return []
