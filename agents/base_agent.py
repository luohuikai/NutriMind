# Agent基类，流式对话 + 工具调用

from __future__ import annotations
import logging
import time
from openai import OpenAI
from typing import Generator

log = logging.getLogger(__name__)

_LLM_COMPLETED = "[LLM_COMPLETED]"


class BaseAgent:
    def __init__(self, config, system_prompt, name):
        self.name   = name
        self.config = config
        # 保留原始模板，切换用户角色时重新本地化
        self._orig_prompt = system_prompt
        self.system_prompt = system_prompt
        self.user_role = None
        self.history = []

        self._client = OpenAI(
            api_key=config["api_key"],
            base_url=config["base_url"],
        )

        self._tools = {}           # 工具注册表
        self._tool_log = []        # 本轮工具调用记录
        self._sources = []         # 本轮引用的数据来源

        # 子类覆盖这个
        self._watch = []

    def set_user_role(self, role):
        from python.modules.agent_config import localize_prompt_for_role
        self.user_role = role
        self.system_prompt = localize_prompt_for_role(self._orig_prompt, role)

    # ---

    def register_tool(self, name, func, description=""):
        self._tools[name] = {"func": func, "description": description}

    def call_tool(self, tool_name, **kwargs):
        if tool_name not in self._tools:
            return {"error": f"工具 {tool_name} 未注册"}
        try:
            result = self._tools[tool_name]["func"](**kwargs)
            self._tool_log.append({
                "tool": tool_name,
                "args": kwargs,
                "result": result,
                "timestamp": time.time()
            })
            return result
        except Exception as e:
            return {"error": str(e)}

    def pre_think(self, context):
        return context

    def post_think(self, reply):
        return reply

    def get_data_sources(self):
        return list(set(self._sources))

    def get_tool_results(self):
        return list(self._tool_log)

    def reset_round(self):
        pass  # 工具记录保留到 _reset_all_tools() 时才清空

    def _reset_all_tools(self):
        self._tool_log.clear()
        self._sources.clear()

    def interested_in(self, entry):
        if hasattr(entry, 'agent') and entry.agent == self.name:
            return False
        for rule in self._watch:
            intent_match = rule.get("intent") == "any" or rule.get("intent") == getattr(entry, 'intent', getattr(entry, 'entry_type', ''))
            sender_match = rule.get("sender") == "any" or rule.get("sender") == getattr(entry, 'agent', '')
            if intent_match and sender_match:
                return True
        return False

    # ---

    def reset_history(self):
        self.history = []

    def _build_messages(self, prompt):
        return (
            [{"role": "system", "content": self.system_prompt}]
            + self.history
            + [{"role": "user", "content": prompt}]
        )

    def trim_history(self, max_turns=2):
        keep = max_turns * 2
        if len(self.history) > keep:
            self.history = self.history[-keep:]

    # FIXME 阈值是试出来的，不一定准
    @staticmethod
    def _is_repeating(buf):
        n = len(buf)
        for win, thld in ((8, 6), (16, 5), (40, 4), (80, 3)):
            if n < win * thld:
                continue
            seg = buf[-win:]
            # 跳过纯 Markdown 格式字符的段（避免 **、--、| 被误判）
            stripped = seg.replace('*', '').replace('-', '').replace('|', '').replace(' ', '')
            if len(stripped) < 3:
                continue
            count, pos = 0, 0
            while True:
                pos = buf.find(seg, pos)
                if pos == -1:
                    break
                count += 1
                pos += win
            if count >= thld:
                return True
        return False

    def respond(self, prompt, max_tokens=4096, max_retries=2):
        """流式调用 LLM，逐 token yield，维护对话历史"""
        self.reset_round()
        enhanced_prompt = self.pre_think(prompt)
        messages = self._build_messages(enhanced_prompt)
        parts = []
        buf = ""
        finish_reason = None
        success = False

        # 部分模型流式模式不可用（如 cc-glm-5），自动降级为非流式
        _model_lower = self.config.get("model", "").lower()
        if any(tag in _model_lower for tag in ("cc-glm", "glm-5")):
            try:
                text = self.call_once(prompt, max_tokens=max_tokens)
                if text:
                    self.history.append({"role": "user", "content": enhanced_prompt})
                    self.history.append({"role": "assistant", "content": text})
                    yield text
                    return
            except Exception as e:
                log.warning(f"[{self.name}] 非流式降级也失败: {e}")
                yield f"[{self.name}暂时无法响应，请稍后重试]"
                return

        # TODO 超时时间写死了，之后改成可配
        for attempt in range(max_retries + 1):
            try:
                parts = []
                buf = ""
                finish_reason = None

                _params = dict(
                    model=self.config["model"],
                    messages=messages,
                    temperature=self.config.get("temperature", 0.7),
                    max_tokens=max_tokens,
                    stream=True,
                    timeout=60,
                )
                # Qwen3 系列需要 enable_thinking 参数
                if "qwen3" in self.config["model"].lower():
                    _params["extra_body"] = {"enable_thinking": False}
                # penalty 参数部分模型不支持，失败时自动降级
                fp = self.config.get("frequency_penalty", 0.0)
                pp = self.config.get("presence_penalty", 0.0)
                if fp or pp:
                    _params["frequency_penalty"] = fp
                    _params["presence_penalty"] = pp
                try:
                    stream = self._client.chat.completions.create(**_params)
                except Exception as _pe:
                    pe_str = str(_pe).lower()
                    if "frequency_penalty" in pe_str or "presence_penalty" in pe_str or "not support" in pe_str or "enable_thinking" in pe_str:
                        log.warning(f"[{self.name}] 参数不支持，降级重试: {_pe}")
                        _params.pop("frequency_penalty", None)
                        _params.pop("presence_penalty", None)
                        _params.pop("extra_body", None)
                        stream = self._client.chat.completions.create(**_params)
                    else:
                        raise

                for chunk in stream:
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    if choice.finish_reason:
                        finish_reason = choice.finish_reason
                    delta = choice.delta.content
                    if not delta:
                        continue
                    parts.append(delta)
                    yield delta
                    buf = (buf + delta)[-600:]
                    if self._is_repeating(buf):
                        log.warning(f"[{self.name}] 重复检测触发，提前终止流式输出")
                        break

                success = True
                break  # 成功则退出重试循环

            except Exception as e:
                if attempt < max_retries:
                    log.warning(f"[{self.name}] 第{attempt+1}次调用失败，重试中: {e}")
                    time.sleep(1)
                else:
                    log.error(f"[{self.name}] 全部重试失败: {e}")

        if not success and not parts:
            fallback = f"[{self.name}暂时无法响应，请稍后重试]"
            parts.append(fallback)
            yield fallback

        if finish_reason == "length":
            log.warning(
                f"[{self.name}] finish_reason=length, 输出被截断 "
                f"(max_tokens={max_tokens})"
            )

        text = "".join(parts)
        text = text.replace(_LLM_COMPLETED, "").rstrip()
        text = self.post_think(text)
        self.history.append({"role": "user", "content": prompt})
        self.history.append({"role": "assistant", "content": text})

    # ---

    def call_once(self, prompt, temperature=0.2, max_tokens=2000, max_retries=2):
        """单次非流式调用，不影响对话历史"""
        for attempt in range(max_retries + 1):
            try:
                _params = dict(
                    model=self.config["model"],
                    messages=[
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    stream=False,
                    timeout=60,
                )
                if "qwen3" in self.config["model"].lower():
                    _params["extra_body"] = {"enable_thinking": False}
                fp = self.config.get("frequency_penalty", 0.0)
                pp = self.config.get("presence_penalty", 0.0)
                if fp or pp:
                    _params["frequency_penalty"] = fp
                    _params["presence_penalty"] = pp
                try:
                    response = self._client.chat.completions.create(**_params)
                except Exception as _pe:
                    pe_str = str(_pe).lower()
                    if "frequency_penalty" in pe_str or "presence_penalty" in pe_str or "not support" in pe_str or "enable_thinking" in pe_str:
                        log.warning(f"[{self.name}] 参数不支持，降级重试: {_pe}")
                        _params.pop("frequency_penalty", None)
                        _params.pop("presence_penalty", None)
                        _params.pop("extra_body", None)
                        response = self._client.chat.completions.create(**_params)
                    else:
                        raise
                text = response.choices[0].message.content or ""
                if response.choices[0].finish_reason == "length":
                    log.warning(
                        f"[{self.name}] call_once finish_reason=length, "
                        f"输出被截断 (max_tokens={max_tokens})"
                    )
                return text.replace(_LLM_COMPLETED, "").rstrip()
            except Exception as e:
                if attempt < max_retries:
                    log.warning(f"[{self.name}] call_once 第{attempt+1}次失败，重试: {e}")
                    time.sleep(1)
                else:
                    log.error(f"[{self.name}] call_once 全部重试失败: {e}")
                    return f"[{self.name}暂时无法响应]"
