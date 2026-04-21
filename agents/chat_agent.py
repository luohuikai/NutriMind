from __future__ import annotations
import re
import json
from agents.base_agent import BaseAgent
from python.modules.agent_config import CHAT_API_CONFIG, CHAT_SYSTEM_PROMPT


class ChatAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            config=CHAT_API_CONFIG,
            system_prompt=CHAT_SYSTEM_PROMPT,
            name="chat",
        )

    def reply(self, history):
        # 返回 (展示文本, 结构化数据)
        raw = self._respond_from_history(history)
        return self._parse_reply(raw)

    def _respond_from_history(self, history):
        messages = [{"role": "system", "content": self.system_prompt}] + history
        params = dict(
            model=self.config["model"],
            messages=messages,
            temperature=self.config.get("temperature", 0.8),
            stream=False,
            timeout=60,
        )
        # Qwen3 系列需要 enable_thinking 参数
        if "qwen3" in self.config["model"].lower():
            params["extra_body"] = {"enable_thinking": False}
        try:
            response = self._client.chat.completions.create(**params)
        except Exception as e:
            # 参数不支持时降级重试
            if "enable_thinking" in str(e).lower():
                params.pop("extra_body", None)
                response = self._client.chat.completions.create(**params)
            else:
                raise
        return response.choices[0].message.content or ""

    @staticmethod
    def _parse_reply(raw):
        # 提取 <READY> 块
        pattern = r"<READY>\s*([\s\S]*?)\s*</READY>"
        match = re.search(pattern, raw)
        if not match:
            return raw.strip(), None

        display = raw[:match.start()].strip()
        try:
            data = json.loads(match.group(1))
            return display, data
        except Exception:
            return display, None
